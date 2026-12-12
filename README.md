# CryptoPredict AI

A local-first research platform for collecting Binance USDⓈ-M Futures market data and building, evaluating, and improving short-horizon market predictions.

> **Status: Phase 1 starter.** This repository is an early data-collection and dashboard foundation. It is not a production prediction engine and does not place trades. No prediction accuracy or profitability is claimed.

## Product direction

The intended platform will support:
- Binance USDⓈ-M USDT perpetual markets.
- 5-minute and 15-minute market analysis.
- Broad market coverage with per-symbol analytics.
- Historical candles, live market snapshots, and market context such as funding and open interest as those collectors are added.
- Versioned prediction records, outcome evaluation, error analysis, and model experiments.
- A dashboard and per-coin views for monitoring data quality and prediction performance.

## What is in this Phase 1 starter

- FastAPI backend foundation.
- Binance USDⓈ-M Futures REST integration for exchange information, 24-hour ticker data, and klines.
- Market ticker collection and persistence in SQLite.
- Binance all-market mini-ticker WebSocket collection.
- Historical candle backfill script for an explicitly selected symbol and interval.
- React + Vite frontend starter dashboard.
- Docker Compose setup for local development.

Not yet implemented: robust multi-market kline WebSocket ingestion, a resumable all-symbol historical backfill manager, full coin-detail analytics, feature engineering, ML training/inference, prediction archive, and automated outcome/learning loop.

## Architecture (current foundation)

```text
Binance USDⓈ-M Futures REST ─┐
                             ├── FastAPI collector ── SQLite
Binance market WebSocket ────┘                         │
                                                      └── React dashboard
```

## Requirements

- Docker Desktop with Docker Compose (recommended), or
- Python 3.11+ and Node.js 20+ for running services separately.

## Run locally with Docker

```bash
cp backend/.env.example backend/.env
docker compose up --build
```

Open the frontend at the URL printed by the Vite service (normally `http://localhost:5173`) and API docs at `http://localhost:8000/docs`.

## Run services separately

### Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

## Historical backfill

Backfill is opt-in and limited to a symbol you specify. Example:

```bash
cd backend
python scripts_backfill.py BTCUSDT --interval 5m --days 30
```

Start with a small date range and monitor API usage and local disk space before expanding collection.

## Configuration and data

Review `backend/.env.example` before running. Do not commit `.env` files, API keys, account credentials, or local database files. The intended initial integration uses public market data and should not require trading permissions or exchange API secrets.

## Development principles

1. Preserve raw market observations and their exchange timestamps.
2. Treat candle close as final only after the exchange confirms the candle is closed.
3. Keep prediction generation separate from evaluation to avoid look-ahead leakage.
4. Store each prediction with creation time, target interval, model/version, inputs, and forecast OHLC/range.
5. Evaluate forecasts using multiple metrics (direction, absolute/percentage error, OHLC error, and range coverage).
6. Backtest with fees, slippage, and funding assumptions before interpreting simulated returns.
7. Never represent a forecast as certainty or a guarantee of profit.

## Safety and scope

This project is for software development, market-data research, and paper evaluation. It does not contain live order execution. Do not add exchange credentials with withdrawal or trading permissions. Short-horizon forecasts are highly uncertain; this software is not financial advice.

## License

No license has been selected yet. Until one is added, all rights are reserved by the repository owner.
