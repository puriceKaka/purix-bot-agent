"""HTTP schemas for data and experiment endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    db_reachable: bool
    schema_version: str | None = None
    data_status: Literal["real", "unavailable", "not_connected"]


class SymbolOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    canonical_name: str
    broker_symbol: str | None
    broker: str | None
    server: str | None
    base_currency: str | None
    quote_currency: str | None
    digits: int | None
    point: float | None
    contract_size: float | None
    tick_size: float | None
    tick_value: float | None
    volume_min: float | None
    volume_step: float | None
    volume_max: float | None
    spread_floating: bool | None
    specification_status: str


class SymbolsResponse(BaseModel):
    data_status: Literal["real", "unavailable", "not_connected"]
    symbols: list[SymbolOut | dict[str, Any]] = Field(default_factory=list)


class BarOut(BaseModel):
    time: datetime
    symbol: str
    timeframe: str
    open: float
    high: float
    low: float
    close: float
    tick_volume: int | None
    spread_points: int | None
    cleaning_version: str


class BarsResponse(BaseModel):
    data_status: Literal["real", "unavailable", "not_connected"]
    bars: list[BarOut | dict[str, Any]] = Field(default_factory=list)


class ExperimentCreate(BaseModel):
    hypothesis_id: str = Field(min_length=1, max_length=128)
    trial_family_id: str = Field(min_length=1, max_length=128)
    trial_index: int = Field(ge=1)
    holding_horizon_seconds: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=200)
    git_commit: str = Field(min_length=1, max_length=64)
    data_snapshot_id: str = Field(min_length=1, max_length=128)
    config_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    prereg_hash: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")
    seed: int
    config_json: dict[str, Any]


class ExperimentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    hypothesis_id: str
    trial_family_id: str
    trial_index: int
    holding_horizon_seconds: int | None
    name: str
    git_commit: str
    data_snapshot_id: str
    config_hash: str
    prereg_hash: str | None
    seed: int
    status: str
    created_at: datetime


class ExperimentListResponse(BaseModel):
    data_status: Literal["real", "unavailable", "not_connected"]
    experiments: list[ExperimentOut] = Field(default_factory=list)


class ExperimentStatusUpdate(BaseModel):
    status: Literal["RUNNING", "SUCCEEDED", "FAILED"]


class ResultCreate(BaseModel):
    metric_name: str = Field(min_length=1, max_length=128)
    split_name: str = Field(min_length=1, max_length=32)
    cost_scenario: Literal["1x", "1.5x", "2x", "3x", "break_even"]
    metric_value: float | None = None
    result_json: dict[str, Any] = Field(default_factory=dict)


class ResultOut(ResultCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int


class ExperimentResultsResponse(BaseModel):
    data_status: Literal["real", "unavailable", "not_connected"]
    experiment_id: UUID
    results: list[ResultOut] = Field(default_factory=list)
