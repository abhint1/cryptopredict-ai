from app.db import connect, init_db
from app.backfill_manager import enqueue_backfill, backfill_summary

def test_backfill_queue_is_idempotent_and_tracks_symbols(tmp_path, monkeypatch):
    from app import config
    monkeypatch.setattr(config.settings, "database_path", str(tmp_path / "test.db"))
    init_db()
    with connect() as conn:
        for symbol, base in [("BTCUSDT", "BTC"), ("WIFUSDT", "WIF")]:
            conn.execute("""INSERT INTO exchange_symbols
              (symbol,pair,base_asset,quote_asset,status,contract_type,onboard_date,updated_at)
              VALUES(?,?,?,?,?,?,?,?)""",
              (symbol,symbol,base,"USDT","TRADING","PERPETUAL",0,1))
    assert enqueue_backfill(7, ["5m", "15m"]) == 4
    assert enqueue_backfill(7, ["5m", "15m"]) == 4
    summary = backfill_summary()
    assert summary["total_symbols"] == 2
    assert summary["statuses"]["queued"]["jobs"] == 4


def test_backfill_can_target_selected_symbols(tmp_path, monkeypatch):
    from app import config
    monkeypatch.setattr(config.settings, "database_path", str(tmp_path / "targeted.db"))
    init_db()
    with connect() as conn:
        for symbol, base in [("BTCUSDT", "BTC"), ("ETHUSDT", "ETH"), ("SOLUSDT", "SOL")]:
            conn.execute(
                """INSERT INTO exchange_symbols
                   (symbol,pair,base_asset,quote_asset,status,contract_type,onboard_date,updated_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (symbol, symbol, base, "USDT", "TRADING", "PERPETUAL", 0, 1),
            )
    assert enqueue_backfill(30, ["5m"], ["BTCUSDT", "ETHUSDT"]) == 2
    with connect() as conn:
        jobs = conn.execute("SELECT symbol,interval FROM backfill_jobs ORDER BY symbol").fetchall()
    assert [(r["symbol"], r["interval"]) for r in jobs] == [
        ("BTCUSDT", "5m"), ("ETHUSDT", "5m")
    ]
