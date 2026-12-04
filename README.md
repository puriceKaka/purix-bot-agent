# PURIX Research

PURIX is a forex research system with a React + Vite dashboard and a Python FastAPI backend. The backend now has a PostgreSQL schema and Alembic migration for symbols, immutable raw bars, cleaned bars, experiment records, and experiment results.

## Current status

- The API can report PostgreSQL health, read symbols and cleaned bars, and record experiment metadata/results.
- The `raw_bars` table is append-only; PostgreSQL rejects updates and deletes.
- Ingestion runs, immutable data-snapshot manifests, and immutable cost-model versions preserve source and assumption provenance. Raw bars can reference the pull that supplied them.
- Cleaned bars, result rows, snapshot manifests, cost-model versions, and experiment lifecycle events reject updates/deletes. Experiment status changes are recorded as separate append-only events.
- Experiments record a preregistered trial family/index and optional holding horizon in seconds. Every candidate horizon must be counted as its own trial; durations are research candidates, not an automatic trading decision.
- MT5 bar timestamps are normalized to UTC using the official Python API contract. The collector also captures the symbol chart mode; only an explicit Bid chart mode marks the raw bar price basis as Bid. Broker specifications and spread interpretation remain separately tracked.
- MT5 demo ingestion and a versioned clean-bar path for verified Bid candles are implemented. The 20/50 EMA plus candle-direction baseline produces an exploratory chronological holdout with spread-only scenarios. This is not a full execution model or an approved strategy; risk configuration and automated order execution do not exist. No market data or strategy results are fabricated. No profitability is claimed.
- The dashboard’s Start/Stop control is not connected to a trading engine. It cannot place an order.

## Local setup

Requirements: Python 3.11+, Node.js/npm, and Docker Desktop (or a separately managed PostgreSQL 16 instance).

1. Copy `.env.example` to `.env` and replace `POSTGRES_PASSWORD` with a private local password. Keep `.env` out of version control.
2. Start PostgreSQL:

   ```powershell
   docker compose up -d database
   ```

3. Create a Python environment and install the API dependencies:

   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r backend/requirements-dev.txt
   ```

4. Apply the schema and start FastAPI:

   ```powershell
   python -m alembic -c backend/alembic.ini upgrade head
   python -m uvicorn api.main:app --reload --app-dir backend/src --host 127.0.0.1 --port 8000
   ```

   API health: `http://127.0.0.1:8000/health`  
   API documentation: `http://127.0.0.1:8000/docs`

5. In a second terminal, start the dashboard:

   ```powershell
   npm install
   npm run dev
   ```

   Vite serves the frontend at `http://localhost:5174` and proxies `/api` to FastAPI.

## Vercel deployment

The root `vercel.json` configures two Vercel Services: the Vite dashboard and the FastAPI backend. The dashboard is served at `/`; requests under `/api/` route to FastAPI. In Vercel, set the project **Root Directory** to the repository root (`.` or blank), so Vercel can read the services configuration. Vercel Services are currently in beta. Add `DATABASE_URL` as a Vercel environment variable and apply the Alembic migrations to that PostgreSQL database before expecting database-backed endpoints to work. MT5 ingestion and order execution are not implemented.

## Checks

From the project root with the virtual environment active:

```powershell
python -m pytest
ruff check backend
mypy backend/src/api
```

## Research and execution boundary

The experiment registry requires a hypothesis identifier, source commit, data snapshot ID, config hash, preregistration hash when available, and fixed seed. Results are stored by split and cost scenario. A stored experiment record is an audit trail; it does not mean the hypothesis passed validation.

MT5 is intended to run only in the Windows ingestion/execution environment. Broker-specific symbol names, specifications, timestamp behavior, and spread interpretation remain unverified until a human runs the agreed MT5 discovery step and supplies its report. Do not enable automation or use live funds based on this scaffold. Any future execution service must be separately implemented with explicit authorization, demo validation, tested risk limits, and a kill switch.

## Position sizing preflight (not an executor)

`collector/risk_sizing.py` contains a fail-closed candidate-size calculator. It uses `order_calc_profit` to calculate one-lot stop loss in account currency, adds caller-supplied measured round-trip commission and slippage, floors volume to the MT5 step, applies a caller-supplied hard lot cap, and checks estimated margin. It returns `READY_FOR_REVIEW`, `SKIP`, or `HALT`; it never calls `order_send` and is not connected to the dashboard or candle collector. A `READY_FOR_REVIEW` result is only a sizing result, not a validated strategy or permission to trade.

The risk fraction (0.25%) and margin fraction (80%) are code constants. The broker-specific `MAX_LOTS_HARD_CAP`, commission, and slippage must be measured/configured by the caller; absent cost inputs or a missing hard cap halt sizing. Stop fills can still exceed the estimate because of gaps and execution slippage. This project still has no order executor, durable trade log, kill switch, or end-to-end demo validation.
# Read-only MT5 demo history collector

The dashboard/backend runs on Vercel, so it cannot read the MT5 terminal installed on your Windows computer. `collector/mt5_readonly.py` is the local bridge: it reads closed candles and symbol specifications from an already-open MT5 **demo** terminal and sends them to the protected `/api/ingest/mt5` endpoint. It has no order-placement code and does not send your MT5 password, account number, or balance.

## Configure the upload token

1. Generate a random token in PowerShell: `py -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. In Vercel, open the **backend** project → **Settings → Environment Variables**. Add `MT5_INGEST_TOKEN` with that token for **Production** and redeploy the backend.
3. Copy `collector/.env.example` to `collector/.env`. It is prefilled with the deployed backend URL. Put the same token in `MT5_INGEST_TOKEN`.
4. Keep `collector/.env` private. Never place the token in frontend variables or commit it.

## Collect demo data from Windows

1. Install the official MT5 desktop terminal and log into the demo account. Keep the terminal open. This collector refuses accounts MT5 does not identify as demo.
2. Use 64-bit CPython 3.13 (not a free-threaded `3.15t` build). Create the isolated collector environment and install its dependencies: `py -3.13 -m venv .venv-mt5`, then `.venv-mt5\Scripts\python.exe -m pip install -r collector\requirements.txt`.
3. Start with a small history pull, for example: `.venv-mt5\Scripts\python.exe collector\mt5_readonly.py --symbols EURUSD --timeframes M5 --bars 500`.
4. Add another pair/timeframe explicitly when ready, for example: `.venv-mt5\Scripts\python.exe collector\mt5_readonly.py --symbols EURUSD,GBPUSD --timeframes M5,H1 --bars 1000`.
5. For continuous updates, run `.venv-mt5\Scripts\python.exe collector\mt5_readonly.py --symbols EURUSD --timeframes M1,M5 --bars 500 --watch`. It uploads the initial history once, then checks every 30 seconds and sends newly closed bars. Set a different interval with `--interval-seconds` (minimum 5). Keep the PC, MT5 demo terminal, and process running; stop with Ctrl+C. This does not upload the still-forming candle or place orders.
6. Open the dashboard and refresh. It will show successful ingestion records and saved symbol metadata.

MT5 rates timestamps are documented as UTC by MetaTrader's Python API, so ingestion stores their normalized UTC value and marks that check verified. The collector also reads the symbol's chart mode; explicit Bid-mode bars that pass OHLC checks are copied into a versioned clean dataset. Raw rows are never rewritten. A fresh pull can create clean derivatives for matching legacy OHLC rows. The candle baseline runs only on clean bars, uses the final 30% as a chronological holdout, and reports observed spread at 1×, 1.5×, 2×, and 3×. Source-reported spread units and point size are not independently verified; commission, swaps, slippage, and execution delay are excluded. There is no configured pass threshold. Results are research-only; no order is analyzed or placed.
