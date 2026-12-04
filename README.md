# PURIX Research

PURIX is a forex research system with a React + Vite dashboard and a Python FastAPI backend. The backend now has a PostgreSQL schema and Alembic migration for symbols, immutable raw bars, cleaned bars, experiment records, and experiment results.

## Current status

- The API can report PostgreSQL health, read symbols and cleaned bars, and record experiment metadata/results.
- The `raw_bars` table is append-only; PostgreSQL rejects updates and deletes.
- Ingestion runs, immutable data-snapshot manifests, and immutable cost-model versions preserve source and assumption provenance. Raw bars can reference the pull that supplied them.
- Cleaned bars, result rows, snapshot manifests, cost-model versions, and experiment lifecycle events reject updates/deletes. Experiment status changes are recorded as separate append-only events.
- Experiments record a preregistered trial family/index and optional holding horizon in seconds. Every candidate horizon must be counted as its own trial; durations are research candidates, not an automatic trading decision.
- Source timestamps, source timezone, spread points, and price basis are stored without silently assuming their meaning. Raw timestamps are not exposed as normalized research bars until a versioned cleaning/time-normalization process creates `clean_bars`.
- MT5 ingestion, data cleaning, cost models, signal evaluation, backtesting, and automated order execution are not implemented yet. No market data or strategy results are fabricated. No profitability is claimed.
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
