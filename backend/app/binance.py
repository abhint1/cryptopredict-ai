import asyncio
import time
from typing import Any
import httpx
from .config import settings
from .db import connect

class BinanceClient:
    def __init__(self):
        self.client = httpx.AsyncClient(base_url=settings.binance_rest_base, timeout=30)

    async def close(self):
        await self.client.aclose()

    async def get(self, path: str, params: dict | None = None):
        response = await self.client.get(path, params=params)
        response.raise_for_status()
        return response.json()

    async def exchange_info(self):
        return await self.get("/fapi/v1/exchangeInfo")

    async def ticker_24h(self):
        return await self.get("/fapi/v1/ticker/24hr")

    async def klines(self, symbol: str, interval: str, start_time: int | None = None,
                     end_time: int | None = None, limit: int = 1500):
        params: dict[str, Any] = {"symbol": symbol, "interval": interval, "limit": limit}
        if start_time is not None: params["startTime"] = start_time
        if end_time is not None: params["endTime"] = end_time
        return await self.get("/fapi/v1/klines", params)

async def sync_symbols(client: BinanceClient) -> int:
    payload = await client.exchange_info()
    now = int(time.time() * 1000)
    rows = [s for s in payload.get("symbols", [])
            if s.get("quoteAsset") == settings.quote_asset
            and s.get("contractType") == "PERPETUAL"
            and s.get("status") == "TRADING"]
    with connect() as conn:
        conn.executemany("""INSERT INTO exchange_symbols
          (symbol,pair,base_asset,quote_asset,status,contract_type,onboard_date,updated_at)
          VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(symbol) DO UPDATE SET
          pair=excluded.pair,base_asset=excluded.base_asset,quote_asset=excluded.quote_asset,
          status=excluded.status,contract_type=excluded.contract_type,
          onboard_date=excluded.onboard_date,updated_at=excluded.updated_at""",
          [(s["symbol"],s.get("pair",s["symbol"]),s["baseAsset"],s["quoteAsset"],
            s["status"],s["contractType"],s.get("onboardDate"),now) for s in rows])
    return len(rows)

async def sync_tickers(client: BinanceClient) -> int:
    data = await client.ticker_24h()
    now = int(time.time() * 1000)
    with connect() as conn:
        active = {r[0] for r in conn.execute("SELECT symbol FROM exchange_symbols")}
        rows = [(x["symbol"],float(x["lastPrice"]),float(x["priceChangePercent"]),
                 float(x["quoteVolume"]),float(x["highPrice"]),float(x["lowPrice"]),now)
                for x in data if x.get("symbol") in active]
        conn.executemany("""INSERT INTO tickers VALUES(?,?,?,?,?,?,?)
          ON CONFLICT(symbol) DO UPDATE SET last_price=excluded.last_price,
          price_change_percent=excluded.price_change_percent,quote_volume=excluded.quote_volume,
          high_price=excluded.high_price,low_price=excluded.low_price,updated_at=excluded.updated_at""", rows)
    return len(rows)

async def backfill_symbol(client: BinanceClient, symbol: str, interval: str,
                          start_ms: int, end_ms: int | None = None) -> int:
    """Paginate historical candles without exceeding Binance's 1500-row page limit."""
    end_ms = end_ms or int(time.time() * 1000)
    cursor, saved = start_ms, 0
    while cursor < end_ms:
        batch = await client.klines(symbol, interval, cursor, end_ms, 1500)
        if not batch: break
        with connect() as conn:
            conn.executemany("""INSERT OR REPLACE INTO candles
              (symbol,interval,open_time,open,high,low,close,volume,close_time,
               quote_volume,trades,taker_buy_base,taker_buy_quote,is_closed)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
              [(symbol,interval,int(k[0]),float(k[1]),float(k[2]),float(k[3]),float(k[4]),
                float(k[5]),int(k[6]),float(k[7]),int(k[8]),float(k[9]),float(k[10])) for k in batch])
        saved += len(batch)
        next_cursor = int(batch[-1][0]) + 1
        if next_cursor <= cursor: break
        cursor = next_cursor
        await asyncio.sleep(0.12)  # be polite to the public REST API
    return saved
