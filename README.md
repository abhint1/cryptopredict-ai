# CryptoPredict AI

A local-first research platform for Binance USDⓈ-M Futures market data and short-horizon prediction research.

> **Current status: Phase 5 — baseline prediction tracking plus walk-forward model comparison.** The app includes active contract discovery, live tickers, resumable all-symbol historical candle backfills, 5m/15m live kline streams, a market explorer, coin detail charts, and technical indicators. A transparent statistical baseline now generates next-candle forecasts and evaluates them after candle close. This is not a trained ML model and has no proven predictive edge. No profitability or accuracy claims are made.

## Current features

- Active USDT perpetual contract discovery and 24-hour market snapshots.
- Live all-market mini-ticker WebSocket collector.
- Live 5m and 15m kline WebSocket ingestion for active symbols. Updates are batched to SQLite once per second; candles remain marked open until Binance confirms close.
- SQLite persistence for symbols, tickers, and 5m/15m OHLCV candles.
- Resumable historical backfill queue across all active USDT perpetual contracts.
- Per-symbol/per-interval job state with cursor, progress, failure message, retry, and restart recovery.
- Three concurrent historical download workers with a small request pacing delay.
- Dashboard to start downloads, inspect queue status, retry failures, and view stored candle coverage.
- Searchable market explorer and individual contract detail pages.
- Candlestick chart plus EMA 20/50/200, RSI 14, MACD, Bollinger Bands, and ATR 14.
- Next-candle 5m/15m OHLC forecasts from an explainable drift + volatility baseline.
- Prediction archive, post-close OHLC scoring, error metrics, and per-symbol/timeframe leaderboard.
- FastAPI docs at `http://localhost:8000/docs`.

## Not implemented yet

- Funding-rate, open-interest, and long/short-ratio collectors.
- Historical downloader optimisation for multi-year/all-contract bulk ingestion.
- Trained ML model, persistent feature store, calibrated uncertainty intervals, and regime-aware model selection.
- Cloud deployment or live order execution.

## Architecture

```text
Binance USD-M Futures REST + WebSocket
              |                 |
        Historical REST     Live tickers + klines
              |                 |
         Backfill queue     Batched candle writer
              |                 |
              +------ SQLite ---+
                        |
              FastAPI + React UI
                        |
          Market explorer / coverage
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

### Run backend tests (from the repository root)

```powershell
cd backend
python -m pytest -q
```

`backend/pytest.ini` sets the backend directory on pytest's import path, so `from app...` imports work consistently on Windows.

## Historical data manager

Open the dashboard's **Historical data manager** panel. Choose a date window and 5m/15m intervals, then click **Start / resume download**.

- Starts with a conservative 7-day window by default.
- Jobs are created for every currently active USDT perpetual contract and selected interval.
- Three workers fetch historical pages; the queue persists in SQLite.
- A backend restart returns interrupted jobs to the queue and resumes from the stored cursor.
- Failed jobs can be retried from the dashboard.
- Requesting a larger history window expands existing jobs; already-covered completed jobs are left complete.
- Live kline updates continue independently while backfill runs.

**Important:** downloading long histories for every contract can consume substantial time, bandwidth, API request capacity, and disk space. Begin with 1–7 days, verify the database and coverage, then expand gradually. Do not start a multi-year all-market download until storage capacity and rate limits have been measured.

## API endpoints

- `GET /api/health`
- `GET /api/markets?limit=500&sort=quote_volume`
- `GET /api/markets?q=WIFUSDT`
- `GET /api/markets/BTCUSDT`
- `GET /api/markets/BTCUSDT/candles?interval=5m&limit=500`
- `GET /api/markets/BTCUSDT/indicators?interval=5m&limit=500`
- `GET /api/admin/backfill/status`
- `POST /api/admin/backfill/start` with JSON such as `{"days":7,"intervals":["5m","15m"]}`
- `POST /api/admin/backfill/retry-failed`
- `GET /api/predictions/summary`
- `POST /api/predictions/generate`
- `GET /api/admin/coverage`
- `POST /api/admin/sync`

The admin endpoints have no authentication and are intended only for local development. Do not expose this API publicly as-is.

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


## Prediction lab (Phase 4)

The first forecast model is a transparent baseline, not a trained AI model. It blends short EMA trend and recent momentum into a capped expected return, then uses recent true-range volatility to form a forecast high/low envelope. It requires at least 25 closed candles for a symbol/timeframe.

A background task creates a forecast for the next 5m or 15m candle and stores it with a model version and timestamps. Once Binance marks that target candle closed, the evaluator records actual OHLC and scores direction correctness, close-price error, OHLC mean absolute percentage error, and range coverage. The dashboard displays aggregate results, latest forecasts, and a symbol/timeframe leaderboard after five evaluated samples. Early leaderboard rows are noisy; do not use them as a trading signal.


## Walk-forward research (Phase 5)

The research endpoint compares four transparent baselines on a selected symbol and timeframe:

- Naive persistence (next close equals the last close).
- Existing drift + ATR baseline.
- EMA/momentum + ATR baseline.
- Mean-reversion + ATR baseline.

It also reports causal features such as 1/3/6/12-candle returns, EMA spread, ATR percentage, realised volatility and volume ratio. The rolling-origin evaluator uses only closed candles earlier than each target candle; it never uses the target candle to build that forecast.

Example:

```text
GET /api/research/walk-forward?symbol=BTCUSDT&interval=5m&limit=1000&min_train=60
```

The response compares direction accuracy, close-price error, OHLC mean absolute percentage error and range coverage. This is an offline historical comparison, not a profitability test or trading signal. Use sufficiently large, chronological samples and later add fees, slippage, funding and untouched out-of-sample periods before drawing conclusions.
