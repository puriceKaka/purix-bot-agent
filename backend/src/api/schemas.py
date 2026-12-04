"""HTTP schemas for data and experiment endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class MT5SymbolIn(BaseModel):
    canonical_name: str = Field(min_length=1, max_length=32)
    broker_symbol: str = Field(min_length=1, max_length=64)
    broker: str | None = Field(default=None, max_length=128)
    server: str | None = Field(default=None, max_length=128)
    base_currency: str | None = Field(default=None, max_length=12)
    quote_currency: str | None = Field(default=None, max_length=12)
    digits: int | None = Field(default=None, ge=0)
    point: float | None = Field(default=None, gt=0)
    contract_size: float | None = Field(default=None, gt=0)
    tick_size: float | None = Field(default=None, gt=0)
    tick_value: float | None = Field(default=None, ge=0)
    volume_min: float | None = Field(default=None, gt=0)
    volume_step: float | None = Field(default=None, gt=0)
    volume_max: float | None = Field(default=None, gt=0)
    spread_floating: bool | None = None
    chart_mode: int | None = Field(default=None, ge=0, le=1)


class MT5BarIn(BaseModel):
    source_timestamp: int = Field(ge=0)
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    tick_volume: int | None = Field(default=None, ge=0)
    spread_points: int | None = Field(default=None, ge=0)
    real_volume: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_ohlc(self) -> MT5BarIn:
        if self.high < max(self.open, self.close, self.low) or self.low > min(self.open, self.close, self.high):
            raise ValueError("OHLC values do not form a valid candle")
        return self


class MT5IngestRequest(BaseModel):
    symbol: MT5SymbolIn
    timeframe: Literal["M1", "M5", "H1"]
    bars: list[MT5BarIn] = Field(min_length=1, max_length=1000)
    source_metadata: dict[str, Any] = Field(default_factory=dict)


class MT5IngestResponse(BaseModel):
    ingestion_run_id: UUID
    symbol: str
    timeframe: str
    rows_received: int
    rows_inserted: int
    rows_duplicate: int
    status: Literal["SUCCEEDED", "PARTIAL"]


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
