import asyncio
import re
import time
from typing import Any

import httpx

from .config import settings
from .db import connect

# Binance USD-M perpetual symbols are ASCII identifiers. Reject malformed
# exchange metadata before it can become a REST URL or a backfill job.
_VALID_SYMBOL = re.compile(r"^[A-Z0-9]{2,30}$")


def is_valid_symbol(symbol: str) -> bool:
    return bool(symbol and symbol.isascii() and _VALID_SYMBOL.fullmatch(symbol))


class BinanceClient:
    def __init__(self):
        self.client = httpx.AsyncClient(
            base_url=settings.binance_rest_base,
            timeout=httpx.Timeout(30.0, connect=10.0),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )
        # One shared gate for every coroutine using this client. A 0.5s gap
        # keeps 1500-limit kline requests comfortably below the IP weight cap.
        self._request_lock = asyncio.Lock()
        self._next_request_at = 0.0
        self._blocked_until = 0.0
        self.min_request_interval = 0.5
        self.max_retries = 5

    async def close(self):
        await self.client.aclose()

    async def _wait_for_request_slot(self):
        async with self._request_lock:
            now = time.monotonic()
            wait_for = max(
                self._next_request_at - now,
                self._blocked_until - now,
                0.0,
            )
            if wait_for:
                await asyncio.sleep(wait_for)
            self._next_request_at = time.monotonic() + self.min_request_interval

    @staticmethod
    def _retry_after(response: httpx.Response, fallback: float) -> float:
        value = response.headers.get("Retry-After")
        if value:
            try:
                return max(float(value), 1.0)
            except ValueError:
                pass
        return fallback

    async def get(self, path: str, params: dict | None = None):
        last_error = None
        for attempt in range(self.max_retries + 1):
            await self._wait_for_request_slot()
            try:
                response = await self.client.get(path, params=params)
                if response.status_code in (418, 429):
                    fallback = (60.0 if response.status_code == 418 else 5.0) * (2 ** attempt)
                    delay = self._retry_after(response, fallback)
                    # Pause all concurrent workers, not just the failing one.
                    self._blocked_until = max(self._blocked_until, time.monotonic() + delay)
                    last_error = httpx.HTTPStatusError(
                        f"Binance rate limited request ({response.status_code}); retrying after {delay:.0f}s",
                        request=response.request,
                        response=response,
                    )
                    if attempt < self.max_retries:
                        continue
                    raise last_error
                if response.status_code >= 500 and attempt < self.max_retries:
                    await asyncio.sleep(min(2 ** attempt, 30))
                    continue
                response.raise_for_status()
                return response.json()
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    raise
                await asyncio.sleep(min(2 ** attempt, 30))
            except httpx.HTTPStatusError:
                raise
        if last_error:
            raise last_error
        raise RuntimeError("Binance request failed without a response")

    async def exchange_info(self):
        return await self.get("/fapi/v1/exchangeInfo")

    async def ticker_24h(self):
        return await self.get("/fapi/v1/ticker/24hr")

    async def klines(
        self,
        symbol: str,
        interval: str,
        start_time: int | None = None,
        end_time: int | None = None,
        limit: int = 1500,
    ):
        symbol = symbol.upper()
        if not is_valid_symbol(symbol):
            raise ValueError(f"Invalid Binance futures symbol: {symbol!r}")
        if interval not in ("1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d"):
            raise ValueError(f"Unsupported kline interval: {interval}")
        params: dict[str, Any] = {"symbol": symbol, "interval": interval, "limit": min(max(limit, 1), 1500)}
        if start_time is not None:
            params["startTime"] = start_time
        if end_time is not None:
            params["endTime"] = end_time
        return await self.get("/fapi/v1/klines", params)


async def sync_symbols(client: BinanceClient) -> int:
    payload = await client.exchange_info()
    now = int(time.time() * 1000)
    rows = [
        s for s in payload.get("symbols", [])
        if s.get("quoteAsset") == settings.quote_asset
        and s.get("contractType") == "PERPETUAL"
        and s.get("status") == "TRADING"
        and is_valid_symbol(s.get("symbol", ""))
    ]
    valid_symbols = [s["symbol"] for s in rows]
    with connect() as conn:
        conn.executemany(
            """INSERT INTO exchange_symbols
              (symbol,pair,base_asset,quote_asset,status,contract_type,onboard_date,updated_at)
              VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(symbol) DO UPDATE SET
              pair=excluded.pair,base_asset=excluded.base_asset,quote_asset=excluded.quote_asset,
              status=excluded.status,contract_type=excluded.contract_type,
              onboard_date=excluded.onboard_date,updated_at=excluded.updated_at""",
            [
                (
                    s["symbol"], s.get("pair", s["symbol"]), s["baseAsset"],
                    s["quoteAsset"], s["status"], s["contractType"],
                    s.get("onboardDate"), now,
                )
                for s in rows
            ],
        )
        # Remove stale/delisted/malformed rows from the active universe and
        # their queued jobs. The list is well below SQLite's parameter limit.
        if valid_symbols:
            placeholders = ",".join("?" for _ in valid_symbols)
            conn.execute(
                f"DELETE FROM backfill_jobs WHERE symbol NOT IN ({placeholders})",
                valid_symbols,
            )
            conn.execute(
                f"DELETE FROM exchange_symbols WHERE symbol NOT IN ({placeholders})",
                valid_symbols,
            )
        else:
            conn.execute("DELETE FROM backfill_jobs")
            conn.execute("DELETE FROM exchange_symbols")
    return len(rows)


async def sync_tickers(client: BinanceClient) -> int:
    data = await client.ticker_24h()
    now = int(time.time() * 1000)
    with connect() as conn:
        active = {r[0] for r in conn.execute("SELECT symbol FROM exchange_symbols")}
        rows = [
            (
                x["symbol"], float(x["lastPrice"]), float(x["priceChangePercent"]),
                float(x["quoteVolume"]), float(x["highPrice"]), float(x["lowPrice"]), now,
            )
            for x in data
            if x.get("symbol") in active
        ]
        conn.executemany(
            """INSERT INTO tickers VALUES(?,?,?,?,?,?,?)
              ON CONFLICT(symbol) DO UPDATE SET last_price=excluded.last_price,
              price_change_percent=excluded.price_change_percent,quote_volume=excluded.quote_volume,
              high_price=excluded.high_price,low_price=excluded.low_price,updated_at=excluded.updated_at""",
            rows,
        )
    return len(rows)


async def backfill_symbol(
    client: BinanceClient,
    symbol: str,
    interval: str,
    start_ms: int,
    end_ms: int | None = None,
) -> int:
    """Paginate historical candles without exceeding Binance's 1500-row page limit."""
    if not is_valid_symbol(symbol.upper()):
        raise ValueError(f"Invalid Binance futures symbol: {symbol!r}")
    end_ms = end_ms or int(time.time() * 1000)
    cursor, saved = start_ms, 0
    while cursor < end_ms:
        batch = await client.klines(symbol, interval, cursor, end_ms, 1500)
        if not batch:
            break
        with connect() as conn:
            conn.executemany(
                """INSERT OR REPLACE INTO candles
                  (symbol,interval,open_time,open,high,low,close,volume,close_time,
                   quote_volume,trades,taker_buy_base,taker_buy_quote,is_closed)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                [
                    (
                        symbol, interval, int(k[0]), float(k[1]), float(k[2]),
                        float(k[3]), float(k[4]), float(k[5]), int(k[6]),
                        float(k[7]), int(k[8]), float(k[9]), float(k[10]),
                    )
                    for k in batch
                ],
            )
        saved += len(batch)
        next_cursor = int(batch[-1][0]) + 1
        if next_cursor <= cursor:
            break
        cursor = next_cursor
    return saved
