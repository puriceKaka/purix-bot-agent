"""PURIX Research API. It reads research data and records experiments; no broker order API exists."""

from __future__ import annotations

import hmac
import logging
import os
from collections.abc import Awaitable, Callable, Generator
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api import config, db
from api.candle_baseline import evaluate_candle_baseline
from api.models import CleanBar, Experiment, ExperimentEvent, ExperimentResult, IngestionRun, RawBar, Symbol
from api.schemas import (
    BarsResponse,
    ExperimentCreate,
    ExperimentListResponse,
    ExperimentOut,
    ExperimentResultsResponse,
    ExperimentStatusUpdate,
    HealthResponse,
    MT5IngestRequest,
    MT5IngestResponse,
    ResultCreate,
    ResultOut,
    SymbolsResponse,
)

app = FastAPI(
    title="PURIX Research API",
    description=(
        "Read-only research data, MT5 demo-terminal ingestion, and experiment registry. "
        "No order execution exists."
    ),
    version="0.2.0",
)
logger = logging.getLogger("purix.mt5_ingest")

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Accept", "Authorization", "Content-Type"],
)


@app.middleware("http")
async def strip_api_prefix(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Let the same API work behind Vercel's public /api route prefix."""
    path = request.scope["path"]
    if path == "/api":
        request.scope["path"] = "/"
    elif path.startswith("/api/"):
        request.scope["path"] = path[4:]
    return await call_next(request)


@app.get("/", include_in_schema=False)
def api_root() -> dict[str, str]:
    """Give direct backend-host visits a useful response instead of a 404."""
    return {
        "service": "PURIX Research API",
        "status": "ok",
        "health": "/health",
        "documentation": "/docs",
    }


@app.get("/favicon.ico", include_in_schema=False)
@app.get("/favicon.png", include_in_schema=False)
def favicon() -> Response:
    """A favicon is not needed on the API host; avoid browser-generated 404s."""
    return Response(status_code=204)


def optional_session() -> Generator[Session | None, None, None]:
    if db.SessionFactory is None:
        yield None
        return
    session = db.SessionFactory()
    try:
        yield session
    finally:
        session.close()


def require_session(session: Session | None) -> Session:
    if session is None:
        raise HTTPException(status_code=503, detail="DATABASE_URL is not configured")
    return session


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Report API and PostgreSQL availability without exposing connection details."""
    if db.engine is None:
        return HealthResponse(db_reachable=False, data_status="not_connected")
    if not db.database_is_reachable():
        return HealthResponse(db_reachable=False, data_status="unavailable")
    schema_version: str | None = None
    try:
        with db.engine.connect() as connection:
            schema_version = connection.execute(
                text("SELECT version_num FROM alembic_version LIMIT 1")
            ).scalar_one_or_none()
    except SQLAlchemyError:
        # A reachable database without migrations is reported as reachable; the schema version stays unknown.
        pass
    return HealthResponse(db_reachable=True, schema_version=schema_version, data_status="real")


@app.get("/symbols", response_model=SymbolsResponse)
def symbols(session: Session | None = Depends(optional_session)) -> SymbolsResponse:
    if session is None:
        return SymbolsResponse(data_status="not_connected")
    try:
        rows = session.scalars(select(Symbol).order_by(Symbol.canonical_name)).all()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database query failed") from exc
    return SymbolsResponse(data_status="real", symbols=rows)


@app.get("/bars", response_model=BarsResponse)
def bars(
    symbol: str = Query(min_length=1, max_length=32),
    timeframe: Literal["M1", "M5", "H1"] = "M5",
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    limit: int = Query(default=500, ge=1, le=5000),
    session: Session | None = Depends(optional_session),
) -> BarsResponse:
    for value in (date_from, date_to):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise HTTPException(status_code=422, detail="timestamps must include an explicit timezone offset")
    if date_from and date_to and date_from >= date_to:
        raise HTTPException(status_code=422, detail="'from' must be earlier than 'to'")
    if session is None:
        return BarsResponse(data_status="not_connected")

    statement = (
        select(CleanBar, Symbol.canonical_name)
        .join(Symbol, Symbol.id == CleanBar.symbol_id)
        .where(Symbol.canonical_name == symbol, CleanBar.timeframe == timeframe)
    )
    if date_from is not None:
        statement = statement.where(CleanBar.bar_time_utc >= date_from)
    if date_to is not None:
        statement = statement.where(CleanBar.bar_time_utc < date_to)
    statement = statement.order_by(CleanBar.bar_time_utc.desc()).limit(limit)
    try:
        rows = session.execute(statement).all()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database query failed") from exc

    ordered = reversed(rows)
    return BarsResponse(
        data_status="real",
        bars=[
            {
                "time": bar.bar_time_utc,
                "symbol": canonical_name,
                "timeframe": bar.timeframe,
                "open": float(bar.open),
                "high": float(bar.high),
                "low": float(bar.low),
                "close": float(bar.close),
                "tick_volume": bar.tick_volume,
                "spread_points": bar.spread_points,
                "cleaning_version": bar.cleaning_version,
            }
            for bar, canonical_name in ordered
        ],
    )


@app.get("/raw-bars")
def raw_bars(
    symbol: str = Query(min_length=1, max_length=32),
    timeframe: Literal["M1", "M5", "H1"] = "M5",
    limit: int = Query(default=500, ge=1, le=5000),
    session: Session | None = Depends(optional_session),
) -> dict[str, object]:
    """Read the exact ingested MT5 bars, including bars not yet eligible for research."""
    if session is None:
        return {"data_status": "not_connected", "bars": []}
    try:
        rows = session.execute(
            select(RawBar, Symbol.canonical_name)
            .join(Symbol, Symbol.id == RawBar.symbol_id)
            .where(Symbol.canonical_name == symbol, RawBar.timeframe == timeframe)
            .order_by(RawBar.source_timestamp.desc())
            .limit(limit)
        ).all()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Raw market history could not be loaded") from exc

    return {
        "data_status": "real",
        "symbol": symbol,
        "timeframe": timeframe,
        "bars": [
            {
                "time": bar.normalized_time_utc or datetime.fromtimestamp(bar.source_timestamp, UTC),
                "symbol": canonical_name,
                "timeframe": bar.timeframe,
                "open": float(bar.open),
                "high": float(bar.high),
                "low": float(bar.low),
                "close": float(bar.close),
                "tick_volume": bar.tick_volume,
                "spread_points": bar.spread_points,
                "timestamp_status": bar.time_status.lower(),
                "price_basis": bar.price_basis.lower(),
                "source": bar.source_name,
            }
            for bar, canonical_name in reversed(rows)
        ],
    }


@app.get("/experiments", response_model=ExperimentListResponse)
def list_experiments(
    limit: int = Query(default=100, ge=1, le=500),
    session: Session | None = Depends(optional_session),
) -> ExperimentListResponse:
    if session is None:
        return ExperimentListResponse(data_status="not_connected")
    try:
        rows = session.scalars(select(Experiment).order_by(Experiment.created_at.desc()).limit(limit)).all()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database query failed") from exc
    return ExperimentListResponse(data_status="real", experiments=rows)


@app.post("/experiments", response_model=ExperimentOut, status_code=201)
def create_experiment(
    payload: ExperimentCreate,
    session: Session | None = Depends(optional_session),
) -> Experiment:
    active_session = require_session(session)
    experiment = Experiment(**payload.model_dump(), status="QUEUED")
    active_session.add(experiment)
    active_session.flush()
    active_session.add(
        ExperimentEvent(
            experiment_id=experiment.id,
            event_type="CREATED",
            from_status=None,
            to_status="QUEUED",
            details={
                "hypothesis_id": experiment.hypothesis_id,
                "trial_family_id": experiment.trial_family_id,
                "trial_index": experiment.trial_index,
                "holding_horizon_seconds": experiment.holding_horizon_seconds,
                "prereg_hash": experiment.prereg_hash,
            },
        )
    )
    try:
        active_session.commit()
        active_session.refresh(experiment)
    except SQLAlchemyError as exc:
        active_session.rollback()
        raise HTTPException(status_code=503, detail="Experiment could not be recorded") from exc
    return experiment


@app.patch("/experiments/{experiment_id}/status", response_model=ExperimentOut)
def update_experiment_status(
    experiment_id: UUID,
    payload: ExperimentStatusUpdate,
    session: Session | None = Depends(optional_session),
) -> Experiment:
    active_session = require_session(session)
    experiment = active_session.get(Experiment, experiment_id)
    if experiment is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    previous_status = experiment.status
    transitions = {
        "QUEUED": {"RUNNING", "FAILED"},
        "RUNNING": {"SUCCEEDED", "FAILED"},
        "SUCCEEDED": set(),
        "FAILED": set(),
    }
    if payload.status not in transitions[experiment.status]:
        raise HTTPException(
            status_code=409, detail=f"Invalid experiment status transition: {experiment.status} -> {payload.status}"
        )
    now = datetime.now(UTC)
    experiment.status = payload.status
    if payload.status == "RUNNING":
        experiment.started_at = now
    if payload.status in {"SUCCEEDED", "FAILED"}:
        experiment.finished_at = now
    active_session.add(
        ExperimentEvent(
            experiment_id=experiment.id,
            event_type="STATUS_CHANGED",
            from_status=previous_status,
            to_status=payload.status,
        )
    )
    try:
        active_session.commit()
        active_session.refresh(experiment)
    except SQLAlchemyError as exc:
        active_session.rollback()
        raise HTTPException(status_code=503, detail="Experiment status could not be recorded") from exc
    return experiment


@app.get("/experiments/{experiment_id}/results", response_model=ExperimentResultsResponse)
def experiment_results(
    experiment_id: UUID,
    session: Session | None = Depends(optional_session),
) -> ExperimentResultsResponse:
    if session is None:
        return ExperimentResultsResponse(data_status="not_connected", experiment_id=experiment_id)
    if session.get(Experiment, experiment_id) is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    rows = session.scalars(
        select(ExperimentResult).where(ExperimentResult.experiment_id == experiment_id).order_by(ExperimentResult.id)
    ).all()
    return ExperimentResultsResponse(data_status="real", experiment_id=experiment_id, results=rows)


@app.post("/experiments/{experiment_id}/results", response_model=ResultOut, status_code=201)
def add_experiment_result(
    experiment_id: UUID,
    payload: ResultCreate,
    session: Session | None = Depends(optional_session),
) -> ExperimentResult:
    active_session = require_session(session)
    experiment = active_session.get(Experiment, experiment_id)
    if experiment is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    result = ExperimentResult(experiment_id=experiment_id, **payload.model_dump())
    active_session.add(result)
    try:
        active_session.commit()
        active_session.refresh(result)
    except SQLAlchemyError as exc:
        active_session.rollback()
        raise HTTPException(
            status_code=409, detail="Result conflicts with an existing metric or could not be stored"
        ) from exc
    return result


@app.post("/ingest/mt5", response_model=MT5IngestResponse, status_code=201)
def ingest_mt5(
    payload: MT5IngestRequest,
    authorization: str | None = Header(default=None),
    session: Session | None = Depends(optional_session),
) -> MT5IngestResponse:
    """Accept bounded MT5 history uploads from the separately authenticated local collector."""
    expected_token = os.getenv("MT5_INGEST_TOKEN", "")
    provided_token = authorization.removeprefix("Bearer ") if authorization else ""
    if not expected_token or not hmac.compare_digest(provided_token, expected_token):
        raise HTTPException(status_code=401, detail="MT5 ingestion is not authorized")
    active_session = require_session(session)

    symbol_data = payload.symbol.model_dump()
    canonical_name = symbol_data.pop("canonical_name")
    chart_mode = symbol_data.pop("chart_mode")
    symbol_row = active_session.scalar(select(Symbol).where(Symbol.canonical_name == canonical_name))
    if symbol_row is None:
        symbol_row = Symbol(
            canonical_name=canonical_name,
            specification_status="UNVERIFIED",
            specification_observed_at=datetime.now(UTC),
            **symbol_data,
        )
        active_session.add(symbol_row)
        active_session.flush()
    else:
        for field, value in symbol_data.items():
            if value is not None:
                setattr(symbol_row, field, value)
        symbol_row.specification_status = "UNVERIFIED"
        symbol_row.specification_observed_at = datetime.now(UTC)
    # Preserve the source property used to determine whether MT5 chart bars
    # represent Bid prices. It is evidence about chart construction, not a
    # blanket verification of every broker trading specification.
    symbol_row.metadata_json = {**(symbol_row.metadata_json or {}), "mt5_chart_mode": chart_mode}

    timestamp_status = "VERIFIED"  # MT5 Python API documents returned bar times as UTC.
    price_basis = "BID" if chart_mode == 0 else "UNVERIFIED"

    run_id = uuid4()
    run = IngestionRun(
        id=run_id,
        source_name="MT5",
        broker=payload.symbol.broker,
        server=payload.symbol.server,
        symbol_name=canonical_name,
        timeframe=payload.timeframe,
        rows_received=len(payload.bars),
        status="RUNNING",
        source_metadata={
            **payload.source_metadata,
            "timestamps": "UTC per official MetaTrader 5 Python API documentation",
            "timestamp_status": timestamp_status,
            "price_basis": price_basis,
            "price_basis_status": "VERIFIED" if price_basis == "BID" else "UNVERIFIED",
        },
    )
    active_session.add(run)
    active_session.flush()

    values = [
        {
            **bar.model_dump(),
            "symbol_id": symbol_row.id,
            "timeframe": payload.timeframe,
            "source_timezone": "UTC",
            "normalized_time_utc": datetime.fromtimestamp(bar.source_timestamp, UTC),
            "time_status": timestamp_status,
            "price_basis": price_basis,
            "source_name": "MT5",
            "snapshot_id": str(run_id),
            "ingestion_run_id": run_id,
        }
        for bar in payload.bars
    ]
    try:
        statement = (
            pg_insert(RawBar)
            .values(values)
            .on_conflict_do_nothing(constraint="uq_raw_bars_source_bar")
            .returning(RawBar.source_timestamp)
        )
        inserted_timestamps = active_session.execute(statement).scalars().all()
        inserted = len(inserted_timestamps)
        run.rows_inserted = inserted
        run.rows_duplicate = len(values) - inserted
        run.status = "SUCCEEDED"
        run.finished_at = datetime.now(UTC)
        clean_count = 0
        if price_basis == "BID":
            uploaded_by_timestamp = {bar.source_timestamp: bar for bar in payload.bars}
            matching_raw_rows = active_session.scalars(
                select(RawBar).where(
                    RawBar.symbol_id == symbol_row.id,
                    RawBar.timeframe == payload.timeframe,
                    RawBar.source_name == "MT5",
                    RawBar.source_timestamp.in_(uploaded_by_timestamp),
                )
            ).all()
            raw_ids = [raw.id for raw in matching_raw_rows]
            existing_clean_ids = set(
                active_session.scalars(
                    select(CleanBar.source_raw_bar_id).where(CleanBar.source_raw_bar_id.in_(raw_ids))
                ).all()
            ) if raw_ids else set()
            clean_rows: list[CleanBar] = []
            for raw in matching_raw_rows:
                uploaded = uploaded_by_timestamp[raw.source_timestamp]
                # Re-promote immutable legacy bars only when this fresh MT5
                # pull confirms the exact OHLC values and the current chart
                # mode explicitly reports Bid prices.
                same_ohlc = all(
                    float(saved) == float(received)
                    for saved, received in (
                        (raw.open, uploaded.open),
                        (raw.high, uploaded.high),
                        (raw.low, uploaded.low),
                        (raw.close, uploaded.close),
                    )
                )
                if not same_ohlc or raw.id in existing_clean_ids:
                    continue
                clean_rows.append(
                    CleanBar(
                        source_raw_bar_id=raw.id,
                        symbol_id=raw.symbol_id,
                        timeframe=raw.timeframe,
                        bar_time_utc=datetime.fromtimestamp(raw.source_timestamp, UTC),
                        open=uploaded.open,
                        high=uploaded.high,
                        low=uploaded.low,
                        close=uploaded.close,
                        tick_volume=uploaded.tick_volume,
                        spread_points=uploaded.spread_points,
                        cleaning_version="mt5_ohlc_v1",
                        time_normalization_version="mt5_utc_v1",
                        quality_flags=[
                            "OHLC_VALID",
                            "TIME_UTC_VERIFIED",
                            "PRICE_BID_VERIFIED",
                            f"RECONFIRMED_BY_INGESTION:{run_id}",
                        ],
                    )
                )
            active_session.add_all(clean_rows)
            clean_count = len(clean_rows)
        run.source_metadata = {**run.source_metadata, "clean_bars_created": clean_count}
        active_session.commit()
    except SQLAlchemyError as exc:
        active_session.rollback()
        original_error = exc.orig
        diagnostics = getattr(original_error, "diag", None)
        logger.error(
            "MT5 ingestion database insert failed request_id=%s error_type=%s sqlstate=%s "
            "constraint=%s table=%s column=%s",
            run_id,
            type(original_error).__name__,
            getattr(original_error, "sqlstate", None),
            getattr(diagnostics, "constraint_name", None),
            getattr(diagnostics, "table_name", None),
            getattr(diagnostics, "column_name", None),
        )
        raise HTTPException(
            status_code=503,
            detail={"message": "MT5 history could not be saved", "reference": str(run_id)},
        ) from exc

    return MT5IngestResponse(
        ingestion_run_id=run_id,
        symbol=canonical_name,
        timeframe=payload.timeframe,
        rows_received=len(values),
        rows_inserted=inserted,
        rows_duplicate=len(values) - inserted,
        status="SUCCEEDED",
    )


@app.get("/research/candle-baseline")
def research_candle_baseline(
    symbol: str = Query(default="EURUSD", min_length=1, max_length=32),
    timeframe: Literal["M1", "M5", "H1"] = "M5",
    limit: int = Query(default=5000, ge=150, le=20000),
    session: Session | None = Depends(optional_session),
) -> dict[str, object]:
    """Compute a candle rule's chronological holdout report from clean Bid bars."""
    if session is None:
        return {"status": "not_connected", "message": "The research database is not connected."}
    symbol_row = session.scalar(select(Symbol).where(Symbol.canonical_name == symbol))
    if symbol_row is None:
        return {"status": "no_symbol", "symbol": symbol, "message": "No matching MT5 symbol is saved."}
    if symbol_row.point is None or float(symbol_row.point) <= 0:
        return {
            "status": "blocked_missing_point",
            "symbol": symbol,
            "message": "Symbol point size is missing; spread costs cannot be calculated.",
        }

    try:
        rows = session.scalars(
            select(CleanBar)
            .where(
                CleanBar.symbol_id == symbol_row.id,
                CleanBar.timeframe == timeframe,
                CleanBar.cleaning_version == "mt5_ohlc_v1",
                CleanBar.time_normalization_version == "mt5_utc_v1",
            )
            .order_by(CleanBar.bar_time_utc.desc())
            .limit(limit)
        ).all()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Clean research bars could not be loaded") from exc
    bars_data = [
        {
            "time": row.bar_time_utc,
            "open": float(row.open),
            "high": float(row.high),
            "low": float(row.low),
            "close": float(row.close),
            "spread_points": row.spread_points,
        }
        for row in reversed(rows)
    ]
    result = evaluate_candle_baseline(
        bars_data,
        point=float(symbol_row.point),
        symbol=symbol,
        timeframe=timeframe,
    )
    return result


@app.get("/ingestion-runs")
def ingestion_runs(
    limit: int = Query(default=20, ge=1, le=100),
    session: Session | None = Depends(optional_session),
) -> dict[str, object]:
    if session is None:
        return {"data_status": "not_connected", "runs": []}
    try:
        rows = session.scalars(select(IngestionRun).order_by(IngestionRun.started_at.desc()).limit(limit)).all()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Ingestion status could not be loaded") from exc
    return {
        "data_status": "real",
        "runs": [
            {
                "id": row.id,
                "source_name": row.source_name,
                "symbol_name": row.symbol_name,
                "timeframe": row.timeframe,
                "rows_received": row.rows_received,
                "rows_inserted": row.rows_inserted,
                "rows_duplicate": row.rows_duplicate,
                "status": row.status,
                "started_at": row.started_at,
                "finished_at": row.finished_at,
                "timestamp_status": (row.source_metadata or {}).get("timestamp_status", "UNVERIFIED").lower(),
                "price_basis_status": (row.source_metadata or {}).get("price_basis_status", "UNVERIFIED").lower(),
            }
            for row in rows
        ],
    }


@app.get("/integrity/latest", status_code=204)
def latest_integrity() -> Response:
    """No integrity report exists until the data-quality milestone is implemented."""
    return Response(status_code=204)
