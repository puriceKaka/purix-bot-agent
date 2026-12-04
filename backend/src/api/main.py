"""PURIX Research API. It reads research data and records experiments; no broker order API exists."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Generator
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api import config, db
from api.models import CleanBar, Experiment, ExperimentEvent, ExperimentResult, Symbol
from api.schemas import (
    BarsResponse,
    ExperimentCreate,
    ExperimentListResponse,
    ExperimentOut,
    ExperimentResultsResponse,
    ExperimentStatusUpdate,
    HealthResponse,
    ResultCreate,
    ResultOut,
    SymbolsResponse,
)

app = FastAPI(
    title="PURIX Research API",
    description="Research data and experiment registry. MT5 ingestion and order execution are not enabled.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Accept", "Content-Type"],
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


@app.get("/ingestion-runs")
def ingestion_runs() -> dict[str, object]:
    """Ingestion records are added with the MT5 ingestion milestone."""
    return {"data_status": "not_connected", "runs": []}


@app.get("/integrity/latest", status_code=204)
def latest_integrity() -> Response:
    """No integrity report exists until the data-quality milestone is implemented."""
    return Response(status_code=204)
