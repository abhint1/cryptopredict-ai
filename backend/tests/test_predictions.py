from app.predictions import build_forecast


def sample_rows(count=60):
    rows = []
    price = 100.0
    for i in range(count):
        next_price = price * (1 + (0.0005 if i % 3 else 0.0002))
        rows.append({
            "open_time": i * 300000, "open": price, "high": next_price + 0.2,
            "low": price - 0.2, "close": next_price, "volume": 1000,
        })
        price = next_price
    return rows


def test_forecast_has_valid_ohlc_ordering():
    result = build_forecast(sample_rows())
    assert result is not None
    assert result["low"] <= min(result["open"], result["close"])
    assert result["high"] >= max(result["open"], result["close"])


def test_forecast_requires_minimum_history():
    assert build_forecast(sample_rows(20)) is None
