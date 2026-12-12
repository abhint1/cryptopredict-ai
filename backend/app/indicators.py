from math import sqrt

def _ema(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    alpha = 2 / (period + 1)
    current = sum(values[:period]) / period
    out[period - 1] = current
    for i in range(period, len(values)):
        current = values[i] * alpha + current * (1 - alpha)
        out[i] = current
    return out

def calculate_indicators(rows: list[dict]) -> dict:
    closes = [float(x["close"]) for x in rows]
    highs = [float(x["high"]) for x in rows]
    lows = [float(x["low"]) for x in rows]
    ema20, ema50, ema200 = (_ema(closes, p) for p in (20, 50, 200))
    rsi = [None] * len(closes)
    if len(closes) > 14:
        gains = [max(closes[i] - closes[i-1], 0) for i in range(1, len(closes))]
        losses = [max(closes[i-1] - closes[i], 0) for i in range(1, len(closes))]
        avg_gain = sum(gains[:14]) / 14
        avg_loss = sum(losses[:14]) / 14
        rsi[14] = 100 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)
        for i in range(15, len(closes)):
            avg_gain = (avg_gain * 13 + gains[i-1]) / 14
            avg_loss = (avg_loss * 13 + losses[i-1]) / 14
            rsi[i] = 100 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)
    ema12, ema26 = _ema(closes, 12), _ema(closes, 26)
    macd_line = [None if a is None or b is None else a-b for a,b in zip(ema12,ema26)]
    valid_macd = [x for x in macd_line if x is not None]
    signal_valid = _ema(valid_macd, 9)
    signal = [None] * len(closes)
    j = 0
    for i, value in enumerate(macd_line):
        if value is not None:
            signal[i] = signal_valid[j]
            j += 1
    bb_mid, bb_upper, bb_lower = [None]*len(closes), [None]*len(closes), [None]*len(closes)
    for i in range(19, len(closes)):
        window = closes[i-19:i+1]
        mean = sum(window)/20
        sd = sqrt(sum((v-mean)**2 for v in window)/20)
        bb_mid[i], bb_upper[i], bb_lower[i] = mean, mean+2*sd, mean-2*sd
    atr = [None] * len(closes)
    tr = [highs[0]-lows[0]] if closes else []
    for i in range(1, len(closes)):
        tr.append(max(highs[i]-lows[i], abs(highs[i]-closes[i-1]), abs(lows[i]-closes[i-1])))
    if len(tr) >= 14:
        current = sum(tr[:14])/14
        atr[13] = current
        for i in range(14, len(tr)):
            current = (current*13+tr[i])/14
            atr[i] = current
    latest = lambda seq: seq[-1] if seq else None
    return {
        "ema20": latest(ema20), "ema50": latest(ema50), "ema200": latest(ema200),
        "rsi14": latest(rsi), "macd": latest(macd_line), "macd_signal": latest(signal),
        "macd_histogram": None if latest(macd_line) is None or latest(signal) is None else latest(macd_line)-latest(signal),
        "bollinger_middle": latest(bb_mid), "bollinger_upper": latest(bb_upper),
        "bollinger_lower": latest(bb_lower), "atr14": latest(atr),
        "samples": len(rows), "note": "Indicators are calculated from stored candles; values are null until enough history exists."
    }
