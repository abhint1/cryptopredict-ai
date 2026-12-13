from app.ml_research import _forecast, _fit_model, MIN_HISTORY, MODEL_VERSION
from app.research import build_features


def rows(count=100):
    result = []
    price = 100.0
    for i in range(count):
        open_price = price
        change = 0.0008 if i % 5 else -0.0005
        close = price * (1 + change)
        result.append({
            "open_time": i * 300000, "open": open_price,
            "high": max(open_price, close) * 1.0015,
            "low": min(open_price, close) * 0.9985,
            "close": close, "volume": 1000 + (i % 17) * 20,
        })
        price = close
    return result


def test_ml_model_trains_on_prior_candles_and_returns_valid_ohlc():
    data = rows()
    model = _fit_model(data, 80)
    forecast = _forecast(model, data[:80])
    assert forecast["method"] == MODEL_VERSION
    assert forecast["low"] <= min(forecast["open"], forecast["close"])
    assert forecast["high"] >= max(forecast["open"], forecast["close"])
    assert -0.03 <= forecast["expected_return"] <= 0.03


def test_ml_feature_vector_is_based_on_closed_history():
    features = build_features(rows(MIN_HISTORY))
    assert features["ema21"] is not None
    assert features["atr_pct"] is not None
