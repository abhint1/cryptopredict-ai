from app import config
from app.db import connect, init_db
from app.data_quality import candle_quality_report


def test_quality_report_detects_gaps_and_invalid_ohlc(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "database_path", str(tmp_path / "quality.db"))
    init_db()
    with connect() as conn:
        rows = [
            ("BTCUSDT", "5m", 0, 299999, 100, 102, 99, 101, 10, 1),
            ("BTCUSDT", "5m", 600000, 899999, 101, 100, 102, 99, 10, 1),
        ]
        conn.executemany(
            """INSERT INTO candles
               (symbol,interval,open_time,close_time,open,high,low,close,volume,is_closed)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            rows,
        )
    report = candle_quality_report("BTCUSDT", "5m", 100)
    assert report["gap_count"] == 1
    assert report["estimated_missing_candles_between_records"] == 1
    assert report["invalid_ohlc_count"] == 1
    assert report["quality_status"] == "issues_found"


def test_quality_report_marks_small_sample_insufficient(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "database_path", str(tmp_path / "small.db"))
    init_db()
    report = candle_quality_report("ETHUSDT", "15m", 100)
    assert report["quality_status"] == "insufficient_data"
    assert report["candles_returned"] == 0
