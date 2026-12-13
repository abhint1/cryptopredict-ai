import time
from .db import connect

INTERVAL_MS = {"5m": 300_000, "15m": 900_000}


def _ema(values, period):
    if len(values) < period:
        return None
    alpha = 2 / (period + 1)
    value = sum(values[:period]) / period
    for item in values[period:]:
        value = alpha * item + (1 - alpha) * value
    return value


def build_forecast(rows):
    """Explainable next-candle baseline using recent drift and ATR-like range."""
    if len(rows) < 25:
        return None
    closes = [float(r["close"]) for r in rows]
    highs = [float(r["high"]) for r in rows]
    lows = [float(r["low"]) for r in rows]
    last = closes[-1]
    ema9, ema21 = _ema(closes, 9), _ema(closes, 21)
    momentum = (closes[-1] / closes[-4] - 1) if closes[-4] else 0.0
    trend = ((ema9 / ema21) - 1) if ema21 else 0.0
    # Conservative drift blend, capped to avoid extreme extrapolation.
    expected_return = max(-0.012, min(0.012, 0.55 * trend + 0.25 * momentum))
    predicted_close = last * (1 + expected_return)
    true_ranges = []
    for i in range(1, len(rows)):
        true_ranges.append(max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        ))
    atr = sum(true_ranges[-14:]) / min(14, len(true_ranges)) if true_ranges else last * 0.005
    half_range = max(atr * 0.65, last * 0.0005)
    predicted_open = last
    predicted_high = max(predicted_open, predicted_close) + half_range * 0.5
    predicted_low = min(predicted_open, predicted_close) - half_range * 0.5
    return {
        "open": predicted_open, "high": predicted_high, "low": predicted_low,
        "close": predicted_close, "expected_return": expected_return,
        "range_width_pct": (predicted_high - predicted_low) / last * 100,
        "method": "drift_atr_baseline_v1",
    }


def generate_pending_predictions(limit_symbols=None):
    now = int(time.time() * 1000)
    created = 0
    with connect() as conn:
        symbols = [r[0] for r in conn.execute(
            "SELECT symbol FROM exchange_symbols WHERE status='TRADING' ORDER BY symbol"
        )]
        if limit_symbols:
            symbols = symbols[:limit_symbols]
        for interval, duration in INTERVAL_MS.items():
            for symbol in symbols:
                rows = conn.execute(
                    "SELECT open_time,open,high,low,close,volume FROM candles "
                    "WHERE symbol=? AND interval=? AND is_closed=1 ORDER BY open_time DESC LIMIT 60",
                    (symbol, interval),
                ).fetchall()
                rows = list(reversed(rows))
                forecast = build_forecast(rows)
                if forecast is None:
                    continue
                source = rows[-1]
                target_open = int(source["open_time"]) + duration
                if target_open <= now - duration:
                    # Avoid generating stale forecasts after a long outage.
                    continue
                cur = conn.execute(
                    """INSERT OR IGNORE INTO predictions
                    (symbol,interval,source_open_time,target_open_time,created_at,model_version,
                     predicted_open,predicted_high,predicted_low,predicted_close,expected_return,
                     range_width_pct,status)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'pending')""",
                    (symbol, interval, int(source["open_time"]), target_open, now,
                     forecast["method"], forecast["open"], forecast["high"], forecast["low"],
                     forecast["close"], forecast["expected_return"], forecast["range_width_pct"]),
                )
                created += cur.rowcount
    return created


def evaluate_closed_predictions():
    evaluated = 0
    with connect() as conn:
        rows = conn.execute(
            """SELECT p.id,p.symbol,p.interval,p.target_open_time,p.predicted_open,
                      p.predicted_high,p.predicted_low,p.predicted_close,p.expected_return,
                      c.open,c.high,c.low,c.close
               FROM predictions p JOIN candles c
                 ON c.symbol=p.symbol AND c.interval=p.interval AND c.open_time=p.target_open_time
               WHERE p.status='pending' AND c.is_closed=1"""
        ).fetchall()
        for p in rows:
            base = max(abs(float(p["open"])), 1e-12)
            actual_direction = 1 if p["close"] > p["open"] else (-1 if p["close"] < p["open"] else 0)
            predicted_direction = 1 if p["predicted_close"] > p["predicted_open"] else (
                -1 if p["predicted_close"] < p["predicted_open"] else 0
            )
            close_error_pct = abs(p["predicted_close"] - p["close"]) / base * 100
            open_error_pct = abs(p["predicted_open"] - p["open"]) / base * 100
            high_error_pct = abs(p["predicted_high"] - p["high"]) / base * 100
            low_error_pct = abs(p["predicted_low"] - p["low"]) / base * 100
            range_covered = int(p["predicted_low"] <= p["low"] and p["predicted_high"] >= p["high"])
            conn.execute(
                """UPDATE predictions SET status='evaluated',evaluated_at=?,
                   actual_open=?,actual_high=?,actual_low=?,actual_close=?,
                   direction_correct=?,open_error_pct=?,high_error_pct=?,low_error_pct=?,
                   close_error_pct=?,ohlc_mae_pct=?,range_covered=?
                   WHERE id=?""",
                (int(time.time() * 1000), p["open"], p["high"], p["low"], p["close"],
                 int(predicted_direction == actual_direction), open_error_pct, high_error_pct,
                 low_error_pct, close_error_pct,
                 (open_error_pct + high_error_pct + low_error_pct + close_error_pct) / 4,
                 range_covered, p["id"]),
            )
            evaluated += 1
    return evaluated


def prediction_summary():
    with connect() as conn:
        totals = conn.execute(
            "SELECT status,COUNT(*) AS n FROM predictions GROUP BY status"
        ).fetchall()
        leaderboard = conn.execute(
            """SELECT symbol,interval,COUNT(*) AS forecasts,
               AVG(direction_correct)*100 AS direction_accuracy_pct,
               AVG(close_error_pct) AS mean_close_error_pct,
               AVG(ohlc_mae_pct) AS mean_ohlc_error_pct,
               AVG(range_covered)*100 AS range_coverage_pct
               FROM predictions WHERE status='evaluated'
               GROUP BY symbol,interval HAVING COUNT(*)>=5
               ORDER BY direction_accuracy_pct DESC,mean_close_error_pct ASC LIMIT 50"""
        ).fetchall()
        recent = conn.execute(
            """SELECT * FROM predictions ORDER BY created_at DESC LIMIT 30"""
        ).fetchall()
        aggregate = conn.execute(
            """SELECT COUNT(*) AS evaluated,AVG(direction_correct)*100 AS direction_accuracy_pct,
               AVG(close_error_pct) AS mean_close_error_pct,
               AVG(ohlc_mae_pct) AS mean_ohlc_error_pct,
               AVG(range_covered)*100 AS range_coverage_pct
               FROM predictions WHERE status='evaluated'"""
        ).fetchone()
    return {
        "counts": {r["status"]: r["n"] for r in totals},
        "overall": dict(aggregate),
        "leaderboard": [dict(r) for r in leaderboard],
        "recent": [dict(r) for r in recent],
        "model": "drift_atr_baseline_v1",
        "note": "Research baseline only. Metrics are descriptive and are not evidence of future profitability.",
    }
