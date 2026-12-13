import asyncio
import logging
import re
import time

from .db import connect

log = logging.getLogger(__name__)
INTERVAL_MS = {"5m": 300_000, "15m": 900_000}
_VALID_SYMBOL = re.compile(r"^[A-Z0-9]{2,30}$")


def enqueue_backfill(days: int, intervals: list[str], selected_symbols: list[str] | None = None) -> int:
    now = int(time.time() * 1000)
    start = now - days * 86_400_000
    with connect() as conn:
        if selected_symbols:
            requested = list(dict.fromkeys(s.strip().upper() for s in selected_symbols if s.strip()))
            if not requested or len(requested) > 50:
                raise ValueError("Provide between 1 and 50 symbols")
            placeholders = ",".join("?" for _ in requested)
            symbols = [
                r[0] for r in conn.execute(
                    f"SELECT symbol FROM exchange_symbols WHERE status='TRADING' AND symbol IN ({placeholders}) ORDER BY symbol",
                    requested,
                )
            ]
            unknown = sorted(set(requested) - set(symbols))
            if unknown:
                raise ValueError("Unknown or inactive symbols: " + ", ".join(unknown))
        else:
            symbols = [
                r[0] for r in conn.execute(
                    "SELECT symbol FROM exchange_symbols WHERE status='TRADING' ORDER BY symbol"
                )
                if _VALID_SYMBOL.fullmatch(r[0]) and r[0].isascii()
            ]
        count = 0
        for symbol in symbols:
            for interval in intervals:
                cur = conn.execute(
                    """
                    INSERT INTO backfill_jobs
                    (symbol,interval,status,start_ms,end_ms,next_start_ms,candles_saved,last_error,updated_at)
                    VALUES(?,?,'queued',?,?,?,0,NULL,?)
                    ON CONFLICT(symbol,interval) DO UPDATE SET
                    start_ms=MIN(backfill_jobs.start_ms,excluded.start_ms),
                    end_ms=MAX(backfill_jobs.end_ms,excluded.end_ms),
                    next_start_ms=CASE
                      WHEN backfill_jobs.status='completed'
                       AND backfill_jobs.start_ms<=excluded.start_ms
                       AND backfill_jobs.end_ms>=excluded.end_ms
                      THEN backfill_jobs.next_start_ms
                      ELSE MIN(backfill_jobs.next_start_ms,excluded.start_ms) END,
                    status=CASE
                      WHEN backfill_jobs.status='running' THEN 'running'
                      WHEN backfill_jobs.status='completed'
                       AND backfill_jobs.start_ms<=excluded.start_ms
                       AND backfill_jobs.end_ms>=excluded.end_ms THEN 'completed'
                      ELSE 'queued' END,
                    last_error=NULL,updated_at=excluded.updated_at
                    """,
                    (symbol, interval, start, now, start, now),
                )
                count += cur.rowcount
    return count


def backfill_summary():
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT status, COUNT(*) AS jobs, COALESCE(SUM(candles_saved),0) AS candles
            FROM backfill_jobs GROUP BY status
            """
        ).fetchall()
        totals = {
            r["status"]: {"jobs": r["jobs"], "candles": r["candles"]}
            for r in rows
        }
        recent = [
            dict(r) for r in conn.execute(
                """
                SELECT symbol,interval,status,candles_saved,last_error,updated_at
                FROM backfill_jobs ORDER BY updated_at DESC LIMIT 12
                """
            )
        ]
        total_symbols = conn.execute(
            "SELECT COUNT(*) FROM exchange_symbols WHERE status='TRADING'"
        ).fetchone()[0]
        coverage = [
            dict(r) for r in conn.execute(
                """
                SELECT interval, COUNT(DISTINCT symbol) AS symbols, COUNT(*) AS candles,
                       MIN(open_time) AS oldest_open_time, MAX(open_time) AS newest_open_time
                FROM candles GROUP BY interval ORDER BY interval
                """
            )
        ]
        raw_coverage = conn.execute(
            """
            SELECT s.symbol, i.interval, COUNT(c.open_time) AS candles,
                   MIN(c.open_time) AS oldest_open_time,
                   MAX(c.open_time) AS newest_open_time,
                   SUM(CASE WHEN c.is_closed=1 THEN 1 ELSE 0 END) AS closed_candles
            FROM exchange_symbols s
            CROSS JOIN (SELECT '5m' AS interval UNION ALL SELECT '15m') i
            LEFT JOIN candles c ON c.symbol=s.symbol AND c.interval=i.interval
            WHERE s.status='TRADING'
            GROUP BY s.symbol,i.interval
            ORDER BY s.symbol,i.interval
            """
        ).fetchall()
        interval_ms = {"5m": 300_000, "15m": 900_000}
        coverage_details = []
        for row in raw_coverage:
            item = dict(row)
            step = interval_ms[item["interval"]]
            if item["candles"] and item["oldest_open_time"] is not None:
                span = max(1, (item["newest_open_time"] - item["oldest_open_time"]) // step + 1)
                item["observed_span_candles"] = span
                item["estimated_missing_candles"] = max(0, span - item["candles"])
                item["coverage_pct"] = round(100 * item["candles"] / span, 2)
                item["history_days"] = round((item["newest_open_time"] - item["oldest_open_time"] + step) / 86_400_000, 2)
            else:
                item.update({"observed_span_candles": 0, "estimated_missing_candles": 0,
                             "coverage_pct": 0.0, "history_days": 0.0})
            coverage_details.append(item)
    return {
        "total_symbols": total_symbols,
        "statuses": totals,
        "recent_jobs": recent,
        "coverage": coverage,
        "coverage_details": coverage_details,
    }


async def _run_job(client, job):
    symbol, interval = job["symbol"], job["interval"]
    cursor, end_ms = job["next_start_ms"], job["end_ms"]
    with connect() as conn:
        conn.execute(
            "UPDATE backfill_jobs SET status='running',last_error=NULL,updated_at=? WHERE symbol=? AND interval=?",
            (int(time.time() * 1000), symbol, interval),
        )
    try:
        while cursor < end_ms:
            batch = await client.klines(symbol, interval, cursor, end_ms, 1500)
            if not batch:
                break
            now_ms = int(time.time() * 1000)
            rows = [
                (
                    symbol, interval, int(k[0]), float(k[1]), float(k[2]),
                    float(k[3]), float(k[4]), float(k[5]), int(k[6]),
                    float(k[7]), int(k[8]), float(k[9]), float(k[10]),
                    1 if int(k[6]) < now_ms else 0,
                )
                for k in batch
            ]
            with connect() as conn:
                conn.executemany(
                    """
                    INSERT INTO candles
                    (symbol,interval,open_time,open,high,low,close,volume,close_time,
                     quote_volume,trades,taker_buy_base,taker_buy_quote,is_closed)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(symbol,interval,open_time) DO UPDATE SET
                    close_time=excluded.close_time,open=excluded.open,high=excluded.high,
                    low=excluded.low,close=excluded.close,volume=excluded.volume,
                    quote_volume=excluded.quote_volume,trades=excluded.trades,
                    taker_buy_base=excluded.taker_buy_base,taker_buy_quote=excluded.taker_buy_quote,
                    is_closed=excluded.is_closed
                    """,
                    rows,
                )
            cursor = int(batch[-1][0]) + INTERVAL_MS[interval]
            with connect() as conn:
                conn.execute(
                    """
                    UPDATE backfill_jobs SET next_start_ms=?,candles_saved=candles_saved+?,
                    updated_at=? WHERE symbol=? AND interval=?
                    """,
                    (cursor, len(batch), int(time.time() * 1000), symbol, interval),
                )
        with connect() as conn:
            conn.execute(
                "UPDATE backfill_jobs SET status='completed',updated_at=? WHERE symbol=? AND interval=?",
                (int(time.time() * 1000), symbol, interval),
            )
    except asyncio.CancelledError:
        with connect() as conn:
            conn.execute(
                "UPDATE backfill_jobs SET status='queued',updated_at=? WHERE symbol=? AND interval=?",
                (int(time.time() * 1000), symbol, interval),
            )
        raise
    except Exception as exc:
        log.exception("Backfill failed for %s %s", symbol, interval)
        with connect() as conn:
            conn.execute(
                "UPDATE backfill_jobs SET status='failed',last_error=?,updated_at=? WHERE symbol=? AND interval=?",
                (str(exc)[:500], int(time.time() * 1000), symbol, interval),
            )


async def run_backfill_queue(client, concurrency: int = 2):
    async def worker():
        while True:
            with connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                job = conn.execute(
                    """
                    SELECT * FROM backfill_jobs WHERE status='queued'
                    ORDER BY updated_at ASC LIMIT 1
                    """
                ).fetchone()
                if job:
                    conn.execute(
                        "UPDATE backfill_jobs SET status='running',updated_at=? WHERE symbol=? AND interval=?",
                        (int(time.time() * 1000), job["symbol"], job["interval"]),
                    )
            if not job:
                return
            await _run_job(client, dict(job))

    await asyncio.gather(*(worker() for _ in range(concurrency)))


def enqueue_undercovered_backfill(days: int, intervals: list[str]) -> dict:
    """Queue only active symbols whose stored history is shorter than the requested window."""
    if days < 1 or days > 365:
        raise ValueError("days must be between 1 and 365")
    if not intervals or any(value not in INTERVAL_MS for value in intervals):
        raise ValueError("intervals must contain 5m and/or 15m")
    now = int(time.time() * 1000)
    cutoff = now - days * 86_400_000
    with connect() as conn:
        rows = conn.execute(
            """SELECT s.symbol, i.interval, MIN(c.open_time) AS oldest_open_time,
                      MAX(c.open_time) AS newest_open_time, COUNT(c.open_time) AS candles
               FROM exchange_symbols s
               CROSS JOIN (SELECT '5m' AS interval UNION ALL SELECT '15m') i
               LEFT JOIN candles c ON c.symbol=s.symbol AND c.interval=i.interval
               WHERE s.status='TRADING' GROUP BY s.symbol,i.interval"""
        ).fetchall()
    by_symbol = {}
    for row in rows:
        if row["interval"] not in intervals:
            continue
        enough = row["candles"] and row["oldest_open_time"] <= cutoff + INTERVAL_MS[row["interval"]]
        if not enough:
            by_symbol.setdefault(row["symbol"], set()).add(row["interval"])
    selected = sorted(by_symbol)
    queued = 0
    for offset in range(0, len(selected), 50):
        chunk = selected[offset:offset + 50]
        chunk_intervals = sorted(set().union(*(by_symbol[s] for s in chunk)))
        # Queue the requested intervals for each candidate. Existing rows are upserted
        # and completed ranges are retained when they already cover the requested window.
        queued += enqueue_backfill(days, intervals, chunk)
    return {"days": days, "intervals": intervals, "undercovered_symbols": len(selected),
            "queued_jobs": queued, "symbols": selected}
