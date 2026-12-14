from __future__ import annotations

from math import sqrt
from .db import connect
from .predictions import build_forecast


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    alpha = 2 / (period + 1)
    current = sum(values[:period]) / period
    for value in values[period:]:
        current = alpha * value + (1 - alpha) * current
    return current


def build_features(rows: list[dict]) -> dict:
    """Build causal features from closed candles only; no future row is read."""
    if not rows:
        return {}
    closes = [float(r["close"]) for r in rows]
    highs = [float(r["high"]) for r in rows]
    lows = [float(r["low"]) for r in rows]
    volumes = [float(r.get("volume") or 0) for r in rows]
    last = closes[-1]
    returns = [(closes[i] / closes[i - 1] - 1) for i in range(1, len(closes)) if closes[i - 1]]
    true_ranges = [
        max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        for i in range(1, len(rows))
    ]
    ema9, ema21 = _ema(closes, 9), _ema(closes, 21)
    recent_returns = returns[-12:]
    volatility = sqrt(sum(x * x for x in recent_returns) / len(recent_returns)) if recent_returns else None
    atr = sum(true_ranges[-14:]) / min(14, len(true_ranges)) if true_ranges else None
    avg_volume = sum(volumes[-20:]) / min(20, len(volumes))
    return {
        "samples": len(rows),
        "last_close": last,
        "return_1": returns[-1] if returns else None,
        "return_3": closes[-1] / closes[-4] - 1 if len(closes) >= 4 and closes[-4] else None,
        "return_6": closes[-1] / closes[-7] - 1 if len(closes) >= 7 and closes[-7] else None,
        "return_12": closes[-1] / closes[-13] - 1 if len(closes) >= 13 and closes[-13] else None,
        "ema9": ema9,
        "ema21": ema21,
        "ema_spread_pct": ((ema9 / ema21) - 1) * 100 if ema9 and ema21 else None,
        "atr14": atr,
        "atr_pct": atr / last * 100 if atr is not None and last else None,
        "realized_volatility_12_pct": volatility * 100 if volatility is not None else None,
        "volume_sma20": avg_volume,
        "volume_ratio": volumes[-1] / avg_volume if avg_volume else None,
    }


def _forecast_from_return(rows: list[dict], expected_return: float, range_atr: float, method: str) -> dict:
    last = float(rows[-1]["close"])
    true_ranges = []
    for i in range(1, len(rows)):
        prev = float(rows[i - 1]["close"])
        high, low = float(rows[i]["high"]), float(rows[i]["low"])
        true_ranges.append(max(high - low, abs(high - prev), abs(low - prev)))
    atr = sum(true_ranges[-14:]) / min(14, len(true_ranges)) if true_ranges else last * 0.005
    close = last * (1 + expected_return)
    half_range = max(atr * range_atr, last * 0.0005)
    open_price = last
    high = max(open_price, close) + half_range * 0.5
    low = min(open_price, close) - half_range * 0.5
    return {
        "open": open_price, "high": high, "low": low, "close": close,
        "expected_return": expected_return,
        "range_width_pct": (high - low) / last * 100,
        "method": method,
    }


def forecast_models(rows: list[dict]) -> dict[str, dict]:
    """Return comparable, deterministic baselines from the same past-only window."""
    if len(rows) < 25:
        return {}
    features = build_features(rows)
    last = features["last_close"]
    drift = build_forecast(rows)
    ema_spread = (features["ema_spread_pct"] or 0) / 100
    momentum = features["return_3"] or 0
    atr_pct = (features["atr_pct"] or 0) / 100
    momentum_return = max(-0.01, min(0.01, 0.45 * ema_spread + 0.35 * momentum))
    # Contrarian baseline is intentionally included as a benchmark, not a signal.
    mean_reversion_return = max(-0.005, min(0.005, -0.20 * ema_spread))
    models = {
        "naive_persistence_v1": _forecast_from_return(rows, 0.0, 0.65, "naive_persistence_v1"),
        "momentum_atr_v2": _forecast_from_return(rows, momentum_return, 0.65, "momentum_atr_v2"),
        "mean_reversion_atr_v1": _forecast_from_return(rows, mean_reversion_return, 0.65, "mean_reversion_atr_v1"),
    }
    if drift:
        models["drift_atr_baseline_v1"] = drift
    return models


def _score(prediction: dict, actual: dict) -> dict:
    base = max(abs(float(actual["open"])), 1e-12)
    predicted_direction = (prediction["close"] > prediction["open"]) - (prediction["close"] < prediction["open"])
    actual_direction = (actual["close"] > actual["open"]) - (actual["close"] < actual["open"])
    errors = {
        key: abs(float(prediction[key]) - float(actual[key])) / base * 100
        for key in ("open", "high", "low", "close")
    }
    return {
        # A flat forecast is an abstention, not automatically a wrong direction.
        "direction_called": int(predicted_direction != 0),
        "direction_correct": int(predicted_direction != 0 and predicted_direction == actual_direction),
        "close_error_pct": errors["close"],
        "ohlc_mae_pct": sum(errors.values()) / 4,
        "range_covered": int(prediction["low"] <= actual["low"] and prediction["high"] >= actual["high"]),
    }


def walk_forward_backtest(symbol: str, interval: str, limit: int = 1000, min_train: int = 60) -> dict:
    """One-step rolling-origin test. Each forecast sees only candles before its target."""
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

    accum: dict[str, list[dict]] = {}
    for target_index in range(min_train, len(data)):
        history = data[:target_index]
        actual = data[target_index]
        for name, forecast in forecast_models(history).items():
            accum.setdefault(name, []).append(_score(forecast, actual))

    results = []
    for name, scores in accum.items():
        count = len(scores)
        results.append({
            "model": name,
            "forecasts": count,
            "directional_forecasts": sum(x["direction_called"] for x in scores),
            "directional_coverage_pct": sum(x["direction_called"] for x in scores) / count * 100,
            "direction_accuracy_pct": (
                sum(x["direction_correct"] for x in scores) /
                sum(x["direction_called"] for x in scores) * 100
                if sum(x["direction_called"] for x in scores) else None
            ),
            "mean_close_error_pct": sum(x["close_error_pct"] for x in scores) / count,
            "mean_ohlc_error_pct": sum(x["ohlc_mae_pct"] for x in scores) / count,
            "range_coverage_pct": sum(x["range_covered"] for x in scores) / count * 100,
        })
    results.sort(key=lambda x: (x["mean_ohlc_error_pct"], x["mean_close_error_pct"]))
    return {
        "symbol": symbol.upper(), "interval": interval, "candles": len(data),
        "min_train": min_train, "tested_forecasts": max(0, len(data) - min_train),
        "models": results,
        "latest_features": build_features(data),
        "methodology": "Chronological rolling-origin one-step evaluation; each forecast uses only earlier closed candles. No model is trained on the test window.",
        "warning": "Historical comparison only. Small samples, market regime changes, fees, slippage and funding can materially change outcomes. Not a trading signal.",
    }
