import sqlite3
from pathlib import Path
from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS exchange_symbols (
 symbol TEXT PRIMARY KEY, pair TEXT NOT NULL, base_asset TEXT NOT NULL,
 quote_asset TEXT NOT NULL, status TEXT NOT NULL, contract_type TEXT NOT NULL,
 onboard_date INTEGER, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tickers (
 symbol TEXT PRIMARY KEY, last_price REAL, price_change_percent REAL,
 quote_volume REAL, high_price REAL, low_price REAL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS candles (
 symbol TEXT NOT NULL, interval TEXT NOT NULL, open_time INTEGER NOT NULL,
 close_time INTEGER NOT NULL, open REAL NOT NULL, high REAL NOT NULL,
 low REAL NOT NULL, close REAL NOT NULL, volume REAL NOT NULL,
 quote_volume REAL, trades INTEGER, taker_buy_base REAL, taker_buy_quote REAL,
 is_closed INTEGER NOT NULL DEFAULT 1,
 PRIMARY KEY(symbol, interval, open_time)
);
CREATE INDEX IF NOT EXISTS idx_candles_lookup ON candles(symbol, interval, open_time DESC);
CREATE TABLE IF NOT EXISTS backfill_jobs (
 symbol TEXT NOT NULL, interval TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'queued',
 start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,
 next_start_ms INTEGER NOT NULL, candles_saved INTEGER NOT NULL DEFAULT 0,
 last_error TEXT, updated_at INTEGER NOT NULL,
 PRIMARY KEY(symbol, interval)
);
CREATE INDEX IF NOT EXISTS idx_backfill_status ON backfill_jobs(status, updated_at);
"""

def connect():
    path = Path(settings.database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn

def init_db():
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.execute("UPDATE backfill_jobs SET status='queued', updated_at=strftime('%s','now')*1000 WHERE status='running'")
