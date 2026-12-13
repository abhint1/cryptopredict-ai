from __future__ import annotations

import time

from .db import connect

INTERVAL_MS = {"5m": 300_000, "15m": 900_000}


def candle_quality_report(symbol: str, interval: str, limit: int = 5000) -> dict:
    if interval not in INTERVAL_MS:
        raise ValueError("interval must be 5m or 15m")
    with connect() as conn:
        rows = conn.execute(
            """SELECT open_time,close_time,open,high,low,close,volume,is_closed
               FROM (
                 SELECT open_time,close_time,open,high,low,close,volume,is_closed
                 FROM candles WHERE symbol=? AND interval=?
                 ORDER BY open_time DESC LIMIT ?
               ) ORDER BY open_time ASC""",
            (symbol.upper(), interval, limit),
        ).fetchall()
    data = [dict(row) for row in rows]
    step = INTERVAL_MS[interval]
    gaps = []
    invalid_ohlc = []
    invalid_volume = []
    unclosed_times = []
    misaligned = 0
    for i, row in enumerate(data):
        opened = int(row["open_time"])
        o, h, l, c = (float(row[k]) for k in ("open", "high", "low", "close"))
        if opened % step:
            misaligned += 1
        if not (l <= min(o, c) <= max(o, c) <= h) or min(o, h, l, c) <= 0:
            invalid_ohlc.append(opened)
        if float(row["volume"]) < 0:
            invalid_volume.append(opened)
        if not row["is_closed"]:
            unclosed_times.append((opened, int(row["close_time"])))
        if i:
            delta = opened - int(data[i - 1]["open_time"])
            if delta > step:
                missing = max(0, delta // step - 1)
                gaps.append({
                    "after_open_time": int(data[i - 1]["open_time"]),
                    "before_open_time": opened,
                    "missing_candles": missing,
                })
            elif delta <= 0:
                gaps.append({
                    "after_open_time": int(data[i - 1]["open_time"]),
                    "before_open_time": opened,
                    "missing_candles": None,
                    "issue": "non_increasing_timestamp",
                })
    closed_count = sum(1 for row in data if row["is_closed"])
    now_ms = int(time.time() * 1000)
    latest_open = int(data[-1]["open_time"]) if data else None
    forming = [opened for opened, close_time in unclosed_times if opened == latest_open and close_time >= now_ms]
    unexpected_unclosed = [opened for opened, _ in unclosed_times if opened not in forming]
    missing_total = sum(g["missing_candles"] or 0 for g in gaps)
    return {
        "symbol": symbol.upper(),
        "interval": interval,
        "candles_returned": len(data),
        "closed_candles": closed_count,
        "oldest_open_time": int(data[0]["open_time"]) if data else None,
        "newest_open_time": int(data[-1]["open_time"]) if data else None,
        "estimated_missing_candles_between_records": missing_total,
        "gap_count": len(gaps),
        "largest_gap": max((g["missing_candles"] or 0 for g in gaps), default=0),
        "invalid_ohlc_count": len(invalid_ohlc),
        "invalid_volume_count": len(invalid_volume),
        "unclosed_candle_count": len(unclosed_times),
        "forming_candle_count": len(forming),
        "unexpected_unclosed_candle_count": len(unexpected_unclosed),
        "misaligned_timestamp_count": misaligned,
        "sample_gaps": gaps[:20],
        "quality_status": (
            "issues_found" if gaps or invalid_ohlc or invalid_volume or unexpected_unclosed or misaligned
            else "insufficient_data" if len(data) < 100
            else "clean"
        ),
        "note": "A latest candle is treated as forming only while its close time is in the future. Older or stale unclosed candles remain integrity issues. Gap counts do not prove exchange data was unavailable.",
    }
