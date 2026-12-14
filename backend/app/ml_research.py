from __future__ import annotations

from math import isfinite
from statistics import mean

from lightgbm import LGBMRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.multioutput import MultiOutputRegressor

from .research import build_features, _score, walk_forward_backtest

FEATURE_KEYS = (
    "return_1", "return_3", "return_6", "return_12",
    "ema_spread_pct", "atr_pct", "realized_volatility_12_pct",
    "volume_ratio",
)
MODEL_VERSION = "random_forest_ohlc_v1"
LIGHTGBM_MODEL_VERSION = "lightgbm_ohlc_v1"
MIN_HISTORY = 40
REFIT_EVERY = 12


def _vector(rows: list[dict]) -> list[float]:
    features = build_features(rows)
    values = [features.get(key) for key in FEATURE_KEYS]
    if any(value is None or not isfinite(float(value)) for value in values):
        raise ValueError("Insufficient candle history to build ML features")
    return [float(value) for value in values]


def _training_example(history: list[dict], target: dict) -> tuple[list[float], list[float]]:
    previous_close = float(history[-1]["close"])
    if previous_close <= 0:
        raise ValueError("Candle close must be positive")
    x = _vector(history)
    y = [
        float(target["close"]) / previous_close - 1.0,
        max(0.0, float(target["high"]) / previous_close - 1.0),
        max(0.0, 1.0 - float(target["low"]) / previous_close),
    ]
    return x, y


def _training_data(data: list[dict], end_index: int) -> tuple[list[list[float]], list[list[float]]]:
    samples_x: list[list[float]] = []
    samples_y: list[list[float]] = []
    # Every feature window ends before its corresponding target candle.
    for target_index in range(MIN_HISTORY, end_index):
        try:
            x, y = _training_example(data[:target_index], data[target_index])
        except (ValueError, ZeroDivisionError):
            continue
        samples_x.append(x)
        samples_y.append(y)
    if len(samples_x) < 20:
        raise ValueError(f"Need at least 20 valid training examples; found {len(samples_x)}")
    return samples_x, samples_y


def _fit_model(data: list[dict], end_index: int) -> RandomForestRegressor:
    samples_x, samples_y = _training_data(data, end_index)
    model = RandomForestRegressor(
        n_estimators=80, max_depth=6, min_samples_leaf=3,
        max_features=0.9, random_state=42, n_jobs=-1,
    )
    model.fit(samples_x, samples_y)
    return model


def _fit_lightgbm_model(data: list[dict], end_index: int) -> MultiOutputRegressor:
    samples_x, samples_y = _training_data(data, end_index)
    # LightGBM is wrapped for the three regression targets: close return,
    # upside excursion and downside excursion.
    model = MultiOutputRegressor(LGBMRegressor(
        n_estimators=100,
        learning_rate=0.035,
        num_leaves=15,
        max_depth=5,
        min_child_samples=10,
        reg_lambda=1.0,
        verbosity=-1,
        random_state=42,
        n_jobs=1,
    ))
    model.fit(samples_x, samples_y)
    return model


def _forecast(model, history: list[dict], model_version: str = MODEL_VERSION) -> dict:
    x = _vector(history)
    close_return, high_excursion, low_excursion = [float(v) for v in model.predict([x])[0]]
    # Bound extreme extrapolations; this is a research baseline, not an order signal.
    close_return = max(-0.03, min(0.03, close_return))
    high_excursion = max(0.0001, min(0.05, high_excursion))
    low_excursion = max(0.0001, min(0.05, low_excursion))
    last_close = float(history[-1]["close"])
    close = last_close * (1 + close_return)
    high = max(last_close, close, last_close * (1 + high_excursion))
    low = min(last_close, close, last_close * (1 - low_excursion))
    return {
        "open": last_close, "high": high, "low": low, "close": close,
        "expected_return": close_return,
        "range_width_pct": (high - low) / last_close * 100,
        "method": model_version,
    }


def _metric_row(model_name: str, scores: list[dict]) -> dict:
    directional = [x for x in scores if x["direction_called"]]
    return {
        "model": model_name,
        "forecasts": len(scores),
        "directional_forecasts": len(directional),
        "directional_coverage_pct": len(directional) / len(scores) * 100 if scores else 0.0,
        "direction_accuracy_pct": (
            mean(x["direction_correct"] for x in directional) * 100
            if directional else None
        ),
        "mean_close_error_pct": mean(x["close_error_pct"] for x in scores),
        "mean_ohlc_error_pct": mean(x["ohlc_mae_pct"] for x in scores),
        "range_coverage_pct": mean(x["range_covered"] for x in scores) * 100,
    }


def ml_walk_forward_backtest(
    symbol: str, interval: str, limit: int = 1000,
    min_train: int = 120, refit_every: int = REFIT_EVERY,
) -> dict:
    """Compare RF and LightGBM on identical expanding-window target candles."""
    from .db import connect

    if refit_every < 1:
        raise ValueError("refit_every must be at least 1")
    if min_train < MIN_HISTORY + 20:
        raise ValueError(f"min_train must be at least {MIN_HISTORY + 20}")

    with connect() as conn:
        rows = conn.execute(
            """SELECT open_time,open,high,low,close,volume FROM (
                 SELECT open_time,open,high,low,close,volume
                 FROM candles WHERE symbol=? AND interval=? AND is_closed=1
                 ORDER BY open_time DESC LIMIT ?
               ) ORDER BY open_time ASC""",
            (symbol.upper(), interval, limit),
        ).fetchall()
    data = [dict(row) for row in rows]
    if len(data) <= min_train:
        return {
            "symbol": symbol.upper(), "interval": interval, "candles": len(data),
            "min_train": min_train, "tested_forecasts": 0, "models": [],
            "message": f"Need more than {min_train} closed candles; found {len(data)}.",
        }

    rf_scores: list[dict] = []
    lgbm_scores: list[dict] = []
    rf_model = None
    lgbm_model = None
    refits = 0
    for target_index in range(min_train, len(data)):
        if rf_model is None or (target_index - min_train) % refit_every == 0:
            # Both learners see exactly the same historical training examples.
            rf_model = _fit_model(data, target_index)
            lgbm_model = _fit_lightgbm_model(data, target_index)
            refits += 1
        history = data[:target_index]
        actual = data[target_index]
        rf_scores.append(_score(_forecast(rf_model, history), actual))
        lgbm_scores.append(_score(
            _forecast(lgbm_model, history, LIGHTGBM_MODEL_VERSION), actual
        ))

    count = len(rf_scores)
    baseline_result = walk_forward_backtest(
        symbol=symbol, interval=interval, limit=limit, min_train=min_train
    )
    if baseline_result.get("tested_forecasts") != count:
        raise RuntimeError("ML and baseline benchmark windows do not match")

    comparison_models = (
        baseline_result.get("models", [])
        + [_metric_row(MODEL_VERSION, rf_scores),
           _metric_row(LIGHTGBM_MODEL_VERSION, lgbm_scores)]
    )
    comparison_models.sort(
        key=lambda x: (x["mean_ohlc_error_pct"], x["mean_close_error_pct"])
    )
    return {
        "symbol": symbol.upper(), "interval": interval, "candles": len(data),
        "min_train": min_train, "tested_forecasts": count,
        "refits": refits, "refit_every": refit_every,
        "models": comparison_models,
        "comparison": {
            "type": "same_window",
            "baseline_tested_forecasts": baseline_result.get("tested_forecasts", 0),
            "ml_tested_forecasts": count,
            "min_train": min_train,
            "note": "All baseline and ML models are scored against the same target candles.",
        },
        "methodology": (
            "Expanding-window walk-forward evaluation. Features use only prior closed candles; "
            "each label is the following candle. RF and LightGBM are periodically refit using "
            "targets strictly earlier than the forecast candle."
        ),
        "warning": (
            "Research benchmark only, not evidence of profitability. Fees, slippage, funding, "
            "regime changes and parameter selection can materially affect results."
        ),
    }
