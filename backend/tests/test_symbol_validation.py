import pytest

from app.binance import is_valid_symbol


@pytest.mark.parametrize(
    "symbol",
    ["BTCUSDT", "WIFUSDT", "1000PEPEUSDT", "BTCUSDC"],
)
def test_accepts_ascii_exchange_identifiers(symbol):
    assert is_valid_symbol(symbol)


@pytest.mark.parametrize(
    "symbol",
    ["", "龙虾USDT", "牛来USDT", "BTC/USDT", "BTC USDT", "btc usdt", "BTC-USDT"],
)
def test_rejects_malformed_or_non_ascii_symbols(symbol):
    assert not is_valid_symbol(symbol)
