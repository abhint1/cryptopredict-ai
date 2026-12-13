from app.research import build_features, forecast_models, walk_forward_backtest


def rows(count=90):
    result = []
    price = 100.0
    for i in range(count):
        open_price = price
        close = price * (1 + (0.001 if i % 4 else -0.0004))
        result.append({
            "open_time": i * 300000, "open": open_price,
            "high": max(open_price, close) * 1.001,
            "low": min(open_price, close) * 0.999,
            "close": close, "volume": 1000 + i,
        })
        price = close
    return result


def test_features_are_built_from_available_history():
    features = build_features(rows())
    assert features["samples"] == 90
    assert features["ema9"] is not None
    assert features["ema21"] is not None
    assert features["atr_pct"] is not None
    assert features["return_12"] is not None


def test_model_forecasts_have_valid_ohlc():
    forecasts = forecast_models(rows())
    assert {"naive_persistence_v1", "momentum_atr_v2", "mean_reversion_atr_v1"} <= set(forecasts)
    for forecast in forecasts.values():
        assert forecast["low"] <= min(forecast["open"], forecast["close"])
        assert forecast["high"] >= max(forecast["open"], forecast["close"])


def test_walk_forward_requires_enough_closed_candles(tmp_path, monkeypatch):
    from app import config
    from app.db import connect, init_db
    monkeypatch.setattr(config.settings, "database_path", str(tmp_path / "research.db"))
    init_db()
    with connect() as conn:
        for row in rows(20):
            conn.execute(
                """INSERT INTO candles(symbol,interval,open_time,close_time,open,high,low,close,volume,is_closed)
                   VALUES(?,?,?,?,?,?,?,?,?,1)""",
                ("BTCUSDT", "5m", row["open_time"], row["open_time"] + 299999,
                 row["open"], row["high"], row["low"], row["close"], row["volume"]),
            )
    result = walk_forward_backtest("BTCUSDT", "5m", limit=100, min_train=15)
    assert result["tested_forecasts"] == 5
    assert result["models"]
