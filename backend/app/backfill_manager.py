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
    return {
        "total_symbols": total_symbols,
        "statuses": totals,
        "recent_jobs": recent,
        "coverage": coverage,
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
