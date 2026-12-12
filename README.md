# CryptoPredict AI

A local-first research platform for Binance USDⓈ-M Futures market data and short-horizon prediction research.

> **Current status: Phase 2 market explorer.** Live tickers, opt-in historical candle backfills, searchable market explorer, individual contract pages, OHLC candlestick visualisation, and technical indicator calculations are included. The ML prediction engine and automated all-symbol candle collector are not yet implemented. No profitability or accuracy claims are made.

## Current features

- Active USDT perpetual contract discovery and 24-hour market snapshots.
- Live all-market mini-ticker WebSocket collector.
- SQLite persistence for exchange symbols, tickers, and 5m/15m OHLCV candles.
- Opt-in historical backfill for an explicitly selected contract and interval.
- Market explorer with full-list search and sorting by volume, price, and 24-hour change.
- Individual market detail pages with 5m/15m candlestick charts.
- EMA 20/50/200, RSI 14, MACD, Bollinger Bands, and ATR 14 calculated from locally stored candles.
- FastAPI docs at `http://localhost:8000/docs`.

## Not implemented yet

- Managed/resumable backfill across all active symbols.
- Live kline WebSocket ingestion and candle finalisation.
- Funding-rate, open-interest, and long/short-ratio collectors.
- Feature store, model training/inference, prediction archive, and outcome evaluation.
- Cloud deployment or live order execution.

## Architecture

```text
Binance USD-M Futures REST + market WebSocket
                    |
                 FastAPI
                    |
             SQLite raw tables
                    |
       React market explorer and coin pages
                    |
        Indicator calculations (on request)
```

## Run locally

Requirements: Python 3.11+, Node.js 20+. Docker is optional.

### Backend (Windows PowerShell)

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Frontend (second terminal)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` and `http://localhost:8000/docs`.

## Historical backfill

Backfill is opt-in and limited to a symbol you specify:

```powershell
cd backend
python scripts_backfill.py BTCUSDT --interval 5m --days 30
python scripts_backfill.py BTCUSDT --interval 15m --days 30
```

Start with a small number of symbols and short date ranges. The script paginates Binance REST requests and uses a unique (symbol, interval, open_time) key to avoid duplicate candles.

## API examples

- `GET /api/health`
- `GET /api/markets?limit=500&sort=quote_volume`
- `GET /api/markets?q=WIFUSDT`
- `GET /api/markets/BTCUSDT`
- `GET /api/markets/BTCUSDT/candles?interval=5m&limit=500`
- `GET /api/markets/BTCUSDT/indicators?interval=5m&limit=500`

## Data and research principles

1. Preserve raw exchange observations and timestamps.
2. Only treat a candle as final after its close is confirmed.
3. Keep features and predictions separate from raw market data.
4. Store every forecast with creation time, target horizon, model version, inputs, and forecast OHLC/range.
5. Evaluate using direction accuracy, price error, OHLC error, and range coverage.
6. Avoid look-ahead leakage; use chronological train/validation/test splits.
7. Include fees, slippage, and funding assumptions in any strategy backtest.
8. Never represent a forecast as certainty or a guarantee of profit.

This is a software research prototype, not financial advice. It does not place trades and should not be connected to exchange trading credentials.
