from app.main import app

def test_routes_exist():
    paths = {r.path for r in app.routes}
    assert "/api/health" in paths
    assert "/api/markets" in paths
    assert "/api/markets/{symbol}/candles" in paths
