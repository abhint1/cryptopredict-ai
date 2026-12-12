import asyncio, logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from .config import settings
from .db import connect, init_db
from .binance import BinanceClient, sync_symbols, sync_tickers
from .collector import ticker_stream

logging.basicConfig(level=logging.INFO)

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    client = BinanceClient()
    try:
        count = await sync_symbols(client)
        await sync_tickers(client)
        logging.info("Loaded %s active USDT perpetual contracts", count)
    except Exception:
        logging.exception("Initial Binance sync failed; API will still start")
    task = asyncio.create_task(ticker_stream())
    app.state.binance = client
    yield
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await client.close()

app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.get("/api/health")
def health():
    with connect() as conn:
        symbols = conn.execute("SELECT COUNT(*) FROM exchange_symbols").fetchone()[0]
        tickers = conn.execute("SELECT COUNT(*) FROM tickers").fetchone()[0]
        candles = conn.execute("SELECT COUNT(*) FROM candles").fetchone()[0]
    return {"status":"ok", "exchange":"Binance USD-M Futures", "symbols":symbols,
            "tickers":tickers, "candles":candles, "prediction_engine":"not_started"}

@app.get("/api/markets")
def markets(q: str | None = None, sort: str = Query("quote_volume", pattern="^(quote_volume|price_change_percent|symbol)$"),
            limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    with connect() as conn:
        sql = """SELECT s.symbol,s.base_asset,s.quote_asset,s.status,t.last_price,
                 t.price_change_percent,t.quote_volume,t.high_price,t.low_price,t.updated_at
                 FROM exchange_symbols s LEFT JOIN tickers t ON s.symbol=t.symbol"""
        params = []
        if q:
            sql += " WHERE s.symbol LIKE ? OR s.base_asset LIKE ?"
            params += [f"%{q.upper()}%", f"%{q.upper()}%"]
        sql += f" ORDER BY {sort} DESC LIMIT ? OFFSET ?"
        params += [limit, offset]
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        total = conn.execute("SELECT COUNT(*) FROM exchange_symbols").fetchone()[0]
    return {"total":total,"items":rows,"limit":limit,"offset":offset}

@app.get("/api/markets/{symbol}")
def market_detail(symbol: str):
    with connect() as conn:
        row = conn.execute("""SELECT s.*,t.last_price,t.price_change_percent,t.quote_volume,
            t.high_price,t.low_price,t.updated_at AS ticker_updated_at
            FROM exchange_symbols s LEFT JOIN tickers t ON s.symbol=t.symbol WHERE s.symbol=?""",
            (symbol.upper(),)).fetchone()
    if not row: raise HTTPException(404, "Unknown active USDT perpetual symbol")
    return dict(row)

@app.get("/api/markets/{symbol}/candles")
def candles(symbol: str, interval: str = Query("5m", pattern="^(5m|15m)$"),
            limit: int = Query(500, ge=1, le=1500)):
    with connect() as conn:
        rows = conn.execute("""SELECT open_time,open,high,low,close,volume,close_time,
            quote_volume,trades,is_closed FROM candles WHERE symbol=? AND interval=?
            ORDER BY open_time DESC LIMIT ?""", (symbol.upper(),interval,limit)).fetchall()
    return {"symbol":symbol.upper(),"interval":interval,"items":[dict(r) for r in reversed(rows)]}

@app.post("/api/admin/sync")
async def admin_sync():
    # Local development only. Do not expose this unauthenticated endpoint publicly.
    client = app.state.binance
    symbols = await sync_symbols(client)
    tickers = await sync_tickers(client)
    return {"symbols_synced":symbols,"tickers_synced":tickers}
