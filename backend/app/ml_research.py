from __future__ import annotations

from math import isfinite
from statistics import mean

from sklearn.ensemble import RandomForestRegressor

from .research import build_features, _score, walk_forward_backtest

FEATURE_KEYS = (
    "return_1", "return_3", "return_6", "return_12",
    "ema_spread_pct", "atr_pct", "realized_volatility_12_pct",
    "volume_ratio",
)
MODEL_VERSION = "random_forest_ohlc_v1"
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


def _fit_model(data: list[dict], end_index: int) -> RandomForestRegressor:
    samples_x: list[list[float]] = []
    samples_y: list[list[float]] = []
    # Each training label is the next candle after its feature window.
    for target_index in range(MIN_HISTORY, end_index):
        history = data[:target_index]
        try:
            x, y = _training_example(history, data[target_index])
        except (ValueError, ZeroDivisionError):
            continue
        samples_x.append(x)
        samples_y.append(y)
    if len(samples_x) < 20:
        raise ValueError(f"Need at least 20 valid training examples; found {len(samples_x)}")
    model = RandomForestRegressor(
        n_estimators=80,
        max_depth=6,
        min_samples_leaf=3,
        max_features=0.9,
        random_state=42,
        n_jobs=-1,
    )
    model.fit(samples_x, samples_y)
    return model


def _forecast(model: RandomForestRegressor, history: list[dict]) -> dict:
    x = _vector(history)
    close_return, high_excursion, low_excursion = [float(v) for v in model.predict([x])[0]]
    # Bound extreme extrapolations; the model is a research baseline, not an order signal.
    close_return = max(-0.03, min(0.03, close_return))
    high_excursion = max(0.0001, min(0.05, high_excursion))
    low_excursion = max(0.0001, min(0.05, low_excursion))
    last_close = float(history[-1]["close"])
    close = last_close * (1 + close_return)
    high = max(last_close, close, last_close * (1 + high_excursion))
    low = min(last_close, close, last_close * (1 - low_excursion))
    return {
        "open": last_close,
        "high": high,
        "low": low,
        "close": close,
        "expected_return": close_return,
        "range_width_pct": (high - low) / last_close * 100,
        "method": MODEL_VERSION,
    }


def ml_walk_forward_backtest(
    symbol: str, interval: str, limit: int = 1000,
    min_train: int = 120, refit_every: int = REFIT_EVERY,
) -> dict:
    """Expanding-window evaluation. Refit cadence never includes the current target."""
    from .db import connect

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
    if min_train < MIN_HISTORY + 20:
        raise ValueError(f"min_train must be at least {MIN_HISTORY + 20}")

    scores: list[dict] = []
    model = None
    refits = 0
    for target_index in range(min_train, len(data)):
        if model is None or (target_index - min_train) % refit_every == 0:
            model = _fit_model(data, target_index)
            refits += 1
        history = data[:target_index]
        prediction = _forecast(model, history)
        scores.append(_score(prediction, data[target_index]))

    count = len(scores)
    # Compare ML and transparent baselines on the exact same target candles.
    # This avoids misleading comparisons when their warm-up windows differ.
    baseline_result = walk_forward_backtest(
        symbol=symbol, interval=interval, limit=limit, min_train=min_train
    )
    if baseline_result.get("tested_forecasts") != count:
        raise RuntimeError("ML and baseline benchmark windows do not match")
    comparison_models = baseline_result.get("models", []) + [{
        "model": MODEL_VERSION,
        "forecasts": count,
        "direction_accuracy_pct": mean(x["direction_correct"] for x in scores) * 100,
        "mean_close_error_pct": mean(x["close_error_pct"] for x in scores),
        "mean_ohlc_error_pct": mean(x["ohlc_mae_pct"] for x in scores),
        "range_coverage_pct": mean(x["range_covered"] for x in scores) * 100,
    }]
    comparison_models.sort(key=lambda x: (x["mean_ohlc_error_pct"], x["mean_close_error_pct"]))
    return {
        "symbol": symbol.upper(),
        "interval": interval,
        "candles": len(data),
        "min_train": min_train,
        "tested_forecasts": count,
        "refits": refits,
        "refit_every": refit_every,
        "models": comparison_models,
        "directional_forecasts": sum(x["direction_called"] for x in scores),
        "directional_coverage_pct": sum(x["direction_called"] for x in scores) / count * 100,
        "direction_accuracy_pct": (
            sum(x["direction_correct"] for x in scores) /
            sum(x["direction_called"] for x in scores) * 100
            if sum(x["direction_called"] for x in scores) else None
        ),
        "comparison": {
            "type": "same_window",
            "baseline_tested_forecasts": baseline_result.get("tested_forecasts", 0),
            "ml_tested_forecasts": count,
            "min_train": min_train,
            "note": "Every listed model is scored against the same target candles.",
        },
        "methodology": (
            "Expanding-window walk-forward evaluation. Features use only prior closed candles; "
            "each label is the following candle. The model is refit periodically using targets "
            "strictly earlier than the forecast candle."
        ),
        "warning": (
            "Research benchmark only. This is not evidence of profitability; fees, slippage, "
            "funding, regime changes and parameter selection can materially affect results."
        ),
    }
