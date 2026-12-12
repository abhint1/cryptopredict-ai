import asyncio, json, logging, time
import websockets
from .config import settings
from .db import connect

log = logging.getLogger(__name__)

async def ticker_stream():
    """Subscribe to Binance USD-M all-market mini tickers; public market data only."""
    url = f"{settings.binance_ws_base}/ws/!ticker@arr"
    while True:
        try:
            async with websockets.connect(url, ping_interval=180, ping_timeout=30, close_timeout=10) as ws:
                log.info("Connected to Binance all-market ticker stream")
                async for raw in ws:
                    payload = json.loads(raw)
                    now = int(time.time() * 1000)
                    with connect() as conn:
                        active = {r[0] for r in conn.execute("SELECT symbol FROM exchange_symbols")}
                        rows = [(x["s"],float(x["c"]),float(x["P"]),float(x["q"]),float(x["h"]),float(x["l"]),now) for x in payload if x.get("s") in active]
                        if rows:
                            conn.executemany("""INSERT INTO tickers VALUES(?,?,?,?,?,?,?)
                              ON CONFLICT(symbol) DO UPDATE SET last_price=excluded.last_price,
                              price_change_percent=excluded.price_change_percent,quote_volume=excluded.quote_volume,
                              high_price=excluded.high_price,low_price=excluded.low_price,updated_at=excluded.updated_at""", rows)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Ticker stream disconnected; retrying in 5 seconds")
            await asyncio.sleep(5)

def _save_kline_batch(rows):
    if not rows:
        return
    with connect() as conn:
        conn.executemany("""
            INSERT INTO candles
            (symbol,interval,open_time,open,high,low,close,volume,close_time,quote_volume,trades,taker_buy_base,taker_buy_quote,is_closed)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(symbol,interval,open_time) DO UPDATE SET
            high=excluded.high,low=excluded.low,close=excluded.close,volume=excluded.volume,
            quote_volume=excluded.quote_volume,trades=excluded.trades,taker_buy_base=excluded.taker_buy_base,
            taker_buy_quote=excluded.taker_buy_quote,is_closed=excluded.is_closed
        """, rows)

async def kline_stream(interval: str):
    """Subscribe to all active contracts and batch candle updates once per second."""
    while True:
        pending = {}
        try:
            with connect() as conn:
                symbols = [r[0].lower() for r in conn.execute("SELECT symbol FROM exchange_symbols WHERE status='TRADING' ORDER BY symbol")]
            if not symbols:
                await asyncio.sleep(10)
                continue
            streams = "/".join(f"{symbol}@kline_{interval}" for symbol in symbols)
            url = f"{settings.binance_ws_base}/stream?streams={streams}"
            async with websockets.connect(url, ping_interval=180, ping_timeout=30, close_timeout=10, max_size=2**22) as ws:
                log.info("Connected %s kline streams for %s", len(symbols), interval)
                while True:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        k = json.loads(raw).get("data", {}).get("k")
                        if not k:
                            continue
                        key = (k["s"], int(k["t"]))
                        pending[key] = (k["s"],interval,int(k["t"]),float(k["o"]),float(k["h"]),float(k["l"]),float(k["c"]),float(k["v"]),int(k["T"]),float(k["q"]),int(k["n"]),float(k["V"]),float(k["Q"]),1 if k["x"] else 0)
                    except asyncio.TimeoutError:
                        if pending:
                            _save_kline_batch(list(pending.values()))
                            pending.clear()
        except asyncio.CancelledError:
            if pending:
                _save_kline_batch(list(pending.values()))
            raise
        except Exception:
            if pending:
                _save_kline_batch(list(pending.values()))
                pending.clear()
            log.exception("Kline stream %s disconnected; retrying in 5 seconds", interval)
            await asyncio.sleep(5)
