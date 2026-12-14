import asyncio, logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from .config import settings
from .db import connect, init_db
from .binance import BinanceClient, sync_symbols, sync_tickers
from .collector import ticker_stream, kline_stream
from .indicators import calculate_indicators
from .backfill_manager import enqueue_backfill, enqueue_undercovered_backfill, backfill_summary, run_backfill_queue
from .predictions import generate_pending_predictions, evaluate_closed_predictions, prediction_summary
from .research import walk_forward_backtest
from .ml_research import ml_walk_forward_backtest
from .data_quality import candle_quality_report

logging.basicConfig(level=logging.INFO)

async def prediction_loop():
    while True:
        try:
            evaluated = evaluate_closed_predictions()
            created = generate_pending_predictions()
            if created or evaluated:
                logging.info("Prediction cycle: %s created, %s evaluated", created, evaluated)
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.exception("Prediction cycle failed")
        await asyncio.sleep(15)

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
    tasks = [
        asyncio.create_task(ticker_stream()),
        asyncio.create_task(kline_stream("5m")),
        asyncio.create_task(kline_stream("15m")),
        asyncio.create_task(prediction_loop()),
    ]
    app.state.binance = client
    app.state.backfill_task = None
    yield
    for task in tasks:
        task.cancel()
    if app.state.backfill_task and not app.state.backfill_task.done():
        app.state.backfill_task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    if app.state.backfill_task:
        await asyncio.gather(app.state.backfill_task, return_exceptions=True)
    await client.close()

app = FastAPI(title=settings.app_name, version="0.3.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

class BackfillRequest(BaseModel):
    days: int = Field(default=7, ge=1, le=365)
    intervals: list[str] = Field(default_factory=lambda: ["5m", "15m"])
    symbols: list[str] | None = Field(default=None, max_length=50)

@app.get("/api/health")
def health():
    with connect() as conn:
        symbols = conn.execute("SELECT COUNT(*) FROM exchange_symbols").fetchone()[0]
        tickers = conn.execute("SELECT COUNT(*) FROM tickers").fetchone()[0]
        candles = conn.execute("SELECT COUNT(*) FROM candles").fetchone()[0]
        closed = conn.execute("SELECT COUNT(*) FROM candles WHERE is_closed=1").fetchone()[0]
    return {"status":"ok", "exchange":"Binance USD-M Futures", "symbols":symbols,
            "tickers":tickers, "candles":candles, "closed_candles":closed,
            "prediction_engine":"drift_atr_baseline_v1"}

@app.get("/api/markets")
def markets(q: str | None = None,
            sort: str = Query("quote_volume", pattern="^(quote_volume|price_change_percent|symbol|last_price)$"),
            order: str = Query("desc", pattern="^(asc|desc)$"),
            limit: int = Query(500, ge=1, le=500), offset: int = Query(0, ge=0)):
    where = ""
    params = []
    if q:
        where = " WHERE s.symbol LIKE ? OR s.base_asset LIKE ?"
        params = [f"%{q.upper()}%", f"%{q.upper()}%"]
    with connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM exchange_symbols s" + where, params).fetchone()[0]
        sql = """SELECT s.symbol,s.base_asset,s.quote_asset,s.status,t.last_price,
                 t.price_change_percent,t.quote_volume,t.high_price,t.low_price,t.updated_at
                 FROM exchange_symbols s LEFT JOIN tickers t ON s.symbol=t.symbol""" + where
        sql += f" ORDER BY {sort} {order.upper()} LIMIT ? OFFSET ?"
        rows = [dict(r) for r in conn.execute(sql, params + [limit, offset]).fetchall()]
    return {"total":total,"items":rows,"limit":limit,"offset":offset,"sort":sort,"order":order}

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

@app.get("/api/markets/{symbol}/indicators")
def market_indicators(symbol: str, interval: str = Query("5m", pattern="^(5m|15m)$"),
                      limit: int = Query(500, ge=1, le=1500)):
    with connect() as conn:
        exists = conn.execute("SELECT 1 FROM exchange_symbols WHERE symbol=?", (symbol.upper(),)).fetchone()
        rows = conn.execute("""SELECT open_time,open,high,low,close,volume FROM candles
            WHERE symbol=? AND interval=? ORDER BY open_time DESC LIMIT ?""",
            (symbol.upper(),interval,limit)).fetchall()
    if not exists:
        raise HTTPException(404, "Unknown active USDT perpetual symbol")
    data = [dict(r) for r in reversed(rows)]
    return {"symbol":symbol.upper(),"interval":interval,**calculate_indicators(data)}

@app.get("/api/admin/backfill/status")
def admin_backfill_status():
    return backfill_summary()

@app.post("/api/admin/backfill/start")
async def admin_backfill_start(request: BackfillRequest):
    intervals = sorted(set(request.intervals))
    if not intervals or any(x not in ("5m", "15m") for x in intervals):
        raise HTTPException(400, "intervals must contain 5m and/or 15m")
    try:
        queued = enqueue_backfill(request.days, intervals, request.symbols)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    task = app.state.backfill_task
    if task is None or task.done():
        app.state.backfill_task = asyncio.create_task(run_backfill_queue(app.state.binance, concurrency=3))
    return {"queued_jobs":queued,"days":request.days,"intervals":intervals,
            "symbols":request.symbols or "all active USDT perpetual symbols",
            "message":"Backfill queued. Existing jobs are preserved and completed jobs are not downloaded again."}

@app.post("/api/admin/backfill/retry-failed")
async def admin_backfill_retry_failed():
    with connect() as conn:
        result = conn.execute("UPDATE backfill_jobs SET status='queued',last_error=NULL,updated_at=strftime('%s','now')*1000 WHERE status='failed'")
        count = result.rowcount
    task = app.state.backfill_task
    if count and (task is None or task.done()):
        app.state.backfill_task = asyncio.create_task(run_backfill_queue(app.state.binance, concurrency=3))
    return {"retried_jobs":count}

@app.get("/api/admin/coverage")
def admin_coverage():
    with connect() as conn:
        rows = conn.execute("""
            SELECT s.symbol, c.interval, COUNT(c.open_time) AS candles,
                   MIN(c.open_time) AS oldest_open_time, MAX(c.open_time) AS newest_open_time,
                   SUM(CASE WHEN c.is_closed=1 THEN 1 ELSE 0 END) AS closed_candles
            FROM exchange_symbols s LEFT JOIN candles c ON c.symbol=s.symbol
            GROUP BY s.symbol,c.interval ORDER BY s.symbol,c.interval
        """).fetchall()
    return {"items":[dict(r) for r in rows]}

@app.post("/api/admin/sync")
async def admin_sync():
    # Local development only. Do not expose this unauthenticated endpoint publicly.
    client = app.state.binance
    symbols = await sync_symbols(client)
    tickers = await sync_tickers(client)
    return {"symbols_synced":symbols,"tickers_synced":tickers}


@app.get("/api/predictions/summary")
def predictions_status():
    return prediction_summary()


@app.post("/api/predictions/generate")
def predictions_generate():
    evaluated = evaluate_closed_predictions()
    created = generate_pending_predictions()
    return {"created": created, "evaluated": evaluated, "model": "drift_atr_baseline_v1"}


@app.get("/api/research/walk-forward")
def research_walk_forward(
    symbol: str = Query(..., min_length=3, max_length=30),
    interval: str = Query("5m", pattern="^(5m|15m)$"),
    limit: int = Query(1000, ge=100, le=5000),
    min_train: int = Query(60, ge=25, le=1000),
):
    with connect() as conn:
        exists = conn.execute("SELECT 1 FROM exchange_symbols WHERE symbol=?", (symbol.upper(),)).fetchone()
    if not exists:
        raise HTTPException(404, "Unknown active USDT perpetual symbol")
    return walk_forward_backtest(symbol, interval, limit, min_train)


@app.get("/api/research/ml-walk-forward")
def research_ml_walk_forward(
    symbol: str = Query(..., min_length=3, max_length=30),
    interval: str = Query("5m", pattern="^(5m|15m)$"),
    limit: int = Query(1000, ge=150, le=2000),
    min_train: int = Query(120, ge=60, le=1000),
    refit_every: int = Query(12, ge=1, le=100),
):
    with connect() as conn:
        exists = conn.execute("SELECT 1 FROM exchange_symbols WHERE symbol=?", (symbol.upper(),)).fetchone()
    if not exists:
        raise HTTPException(404, "Unknown active USDT perpetual symbol")
    try:
        return ml_walk_forward_backtest(symbol, interval, limit, min_train, refit_every)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/research/data-quality")
def research_data_quality(
    symbol: str = Query(..., min_length=3, max_length=30),
    interval: str = Query("5m", pattern="^(5m|15m)$"),
    limit: int = Query(5000, ge=100, le=20000),
):
    with connect() as conn:
        exists = conn.execute("SELECT 1 FROM exchange_symbols WHERE symbol=?", (symbol.upper(),)).fetchone()
    if not exists:
        raise HTTPException(404, "Unknown active USDT perpetual symbol")
    return candle_quality_report(symbol, interval, limit)


@app.get("/api/research/universe")
def research_universe(
    symbols: str = Query("BTCUSDT,ETHUSDT,SOLUSDT", min_length=3, max_length=600),
    interval: str = Query("5m", pattern="^(5m|15m)$"),
    limit: int = Query(1000, ge=100, le=1500),
    min_train: int = Query(120, ge=60, le=1000),
):
    requested = list(dict.fromkeys(s.strip().upper() for s in symbols.split(",") if s.strip()))
    if not requested or len(requested) > 10:
        raise HTTPException(422, "Provide between 1 and 10 comma-separated symbols")
    results = []
    for symbol in requested:
        with connect() as conn:
            exists = conn.execute("SELECT 1 FROM exchange_symbols WHERE symbol=?", (symbol,)).fetchone()
        if not exists:
            results.append({"symbol": symbol, "error": "Unknown active USDT perpetual symbol"})
            continue
        results.append({
            "symbol": symbol,
            "data_quality": candle_quality_report(symbol, interval, limit),
            "baseline_backtest": walk_forward_backtest(symbol, interval, limit, min_train),
        })
    return {
        "interval": interval, "requested_symbols": requested, "results": results,
        "warning": "Compare only symbols with sufficient, clean and comparable historical coverage.",
    }


@app.get("/api/research/universe-ml")
def research_universe_ml(
    symbols: str = Query("BTCUSDT,ETHUSDT,SOLUSDT", min_length=3, max_length=600),
    interval: str = Query("5m", pattern="^(5m|15m)$"),
    limit: int = Query(1000, ge=150, le=2000),
    min_train: int = Query(120, ge=60, le=1000),
    refit_every: int = Query(12, ge=1, le=100),
):
    requested = list(dict.fromkeys(s.strip().upper() for s in symbols.split(",") if s.strip()))
    if not requested or len(requested) > 10:
        raise HTTPException(422, "Provide between 1 and 10 comma-separated symbols")
    results = []
    for symbol in requested:
        with connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM exchange_symbols WHERE symbol=?", (symbol,)
            ).fetchone()
        if not exists:
            results.append({"symbol": symbol, "error": "Unknown active USDT perpetual symbol"})
            continue
        try:
            quality = candle_quality_report(symbol, interval, limit)
            benchmark = ml_walk_forward_backtest(
                symbol, interval, limit, min_train, refit_every
            )
            results.append({
                "symbol": symbol, "data_quality": quality,
                "benchmark": benchmark,
            })
        except ValueError as exc:
            results.append({"symbol": symbol, "error": str(exc)})
    return {
        "interval": interval, "requested_symbols": requested,
        "results": results,
        "warning": (
            "Research only. Compare symbols only when candle coverage and market history "
            "are sufficiently comparable. No result is a trading signal."
        ),
    }


@app.post("/api/admin/backfill/undercovered")
async def admin_backfill_undercovered(request: BackfillRequest):
    intervals = sorted(set(request.intervals))
    if not intervals or any(x not in ("5m", "15m") for x in intervals):
        raise HTTPException(400, "intervals must contain 5m and/or 15m")
    try:
        result = enqueue_undercovered_backfill(request.days, intervals)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    task = app.state.backfill_task
    if result["queued_jobs"] and (task is None or task.done()):
        app.state.backfill_task = asyncio.create_task(run_backfill_queue(app.state.binance, concurrency=3))
    result["symbols"] = result["symbols"][:20]
    result["message"] = "Only symbols with insufficient history were queued. Existing candle rows are safely upserted."
    return result
