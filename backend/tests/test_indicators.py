from app.indicators import calculate_indicators

def make_rows(n=260):
    rows=[]
    for i in range(n):
        close=100+i*0.25
        rows.append({"open_time":i,"open":close-0.1,"high":close+0.5,
                     "low":close-0.5,"close":close,"volume":1000})
    return rows

def test_indicators_return_values_after_warmup():
    result=calculate_indicators(make_rows())
    assert result["samples"]==260
    assert result["ema20"] is not None
    assert result["ema50"] is not None
    assert result["ema200"] is not None
    assert result["rsi14"] is not None
    assert result["atr14"] is not None

def test_indicators_are_null_when_history_is_insufficient():
    result=calculate_indicators(make_rows(10))
    assert result["ema20"] is None
    assert result["ema200"] is None
    assert result["rsi14"] is None
