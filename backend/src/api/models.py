"""Initial PostgreSQL schema for immutable market data and research records."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSON_VALUE = JSON().with_variant(JSONB, "postgresql")


class Base(DeclarativeBase):
    pass


class Symbol(Base):
    __tablename__ = "symbols"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canonical_name: Mapped[str] = mapped_column(String(32), unique=True)
    broker_symbol: Mapped[str | None] = mapped_column(String(64))
    broker: Mapped[str | None] = mapped_column(String(128))
    server: Mapped[str | None] = mapped_column(String(128))
    base_currency: Mapped[str | None] = mapped_column(String(12))
    quote_currency: Mapped[str | None] = mapped_column(String(12))
    digits: Mapped[int | None] = mapped_column(Integer)
    point: Mapped[float | None] = mapped_column(Numeric(24, 12))
    contract_size: Mapped[float | None] = mapped_column(Numeric(24, 8))
    tick_size: Mapped[float | None] = mapped_column(Numeric(24, 12))
    tick_value: Mapped[float | None] = mapped_column(Numeric(24, 8))
    volume_min: Mapped[float | None] = mapped_column(Numeric(18, 8))
    volume_step: Mapped[float | None] = mapped_column(Numeric(18, 8))
    volume_max: Mapped[float | None] = mapped_column(Numeric(18, 8))
    spread_floating: Mapped[bool | None] = mapped_column(Boolean)
    specification_status: Mapped[str] = mapped_column(String(16), default="UNVERIFIED")
    specification_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON_VALUE, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    raw_bars: Mapped[list[RawBar]] = relationship(back_populates="symbol")
    clean_bars: Mapped[list[CleanBar]] = relationship(back_populates="symbol")

    __table_args__ = (
        CheckConstraint("specification_status IN ('VERIFIED', 'UNVERIFIED')", name="ck_symbols_spec_status"),
        CheckConstraint("digits IS NULL OR digits >= 0", name="ck_symbols_digits_nonnegative"),
        CheckConstraint("point IS NULL OR point > 0", name="ck_symbols_point_positive"),
        CheckConstraint("tick_size IS NULL OR tick_size > 0", name="ck_symbols_tick_size_positive"),
        CheckConstraint("tick_value IS NULL OR tick_value >= 0", name="ck_symbols_tick_value_nonnegative"),
        CheckConstraint("volume_min IS NULL OR volume_min > 0", name="ck_symbols_volume_min_positive"),
        CheckConstraint("volume_step IS NULL OR volume_step > 0", name="ck_symbols_volume_step_positive"),
        CheckConstraint("volume_max IS NULL OR volume_max > 0", name="ck_symbols_volume_max_positive"),
        CheckConstraint(
            "volume_min IS NULL OR volume_max IS NULL OR volume_min <= volume_max",
            name="ck_symbols_volume_bounds_order",
        ),
    )


class RawBar(Base):
    __tablename__ = "raw_bars"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    symbol_id: Mapped[int] = mapped_column(ForeignKey("symbols.id", ondelete="RESTRICT"), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(3), nullable=False)
    source_timestamp: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="Original source epoch; interpretation is recorded separately"
    )
    source_timezone: Mapped[str | None] = mapped_column(String(64))
    normalized_time_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    time_status: Mapped[str] = mapped_column(String(16), default="UNVERIFIED")
    open: Mapped[float] = mapped_column(Numeric(24, 12), nullable=False)
    high: Mapped[float] = mapped_column(Numeric(24, 12), nullable=False)
    low: Mapped[float] = mapped_column(Numeric(24, 12), nullable=False)
    close: Mapped[float] = mapped_column(Numeric(24, 12), nullable=False)
    tick_volume: Mapped[int | None] = mapped_column(BigInteger)
    spread_points: Mapped[int | None] = mapped_column(
        Integer, comment="Value copied from source bar; units remain broker-specific until verified"
    )
    real_volume: Mapped[int | None] = mapped_column(BigInteger)
    price_basis: Mapped[str] = mapped_column(String(16), default="UNVERIFIED")
    source_name: Mapped[str] = mapped_column(String(64), default="MT5")
    snapshot_id: Mapped[str | None] = mapped_column(String(128))
    ingestion_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("ingestion_runs.id", ondelete="RESTRICT"))
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    symbol: Mapped[Symbol] = relationship(back_populates="raw_bars")

    __table_args__ = (
        UniqueConstraint("symbol_id", "timeframe", "source_timestamp", "source_name", name="uq_raw_bars_source_bar"),
        CheckConstraint("timeframe IN ('M1', 'M5', 'H1')", name="ck_raw_bars_timeframe"),
        CheckConstraint("time_status IN ('VERIFIED', 'UNVERIFIED')", name="ck_raw_bars_time_status"),
        CheckConstraint("price_basis IN ('BID', 'ASK', 'MID', 'UNVERIFIED')", name="ck_raw_bars_price_basis"),
        CheckConstraint("high >= low AND high >= open AND high >= close", name="ck_raw_bars_high_valid"),
        CheckConstraint("low <= open AND low <= close", name="ck_raw_bars_low_valid"),
        CheckConstraint("tick_volume IS NULL OR tick_volume >= 0", name="ck_raw_bars_tick_volume_nonnegative"),
        CheckConstraint("real_volume IS NULL OR real_volume >= 0", name="ck_raw_bars_real_volume_nonnegative"),
        CheckConstraint("spread_points IS NULL OR spread_points >= 0", name="ck_raw_bars_spread_nonnegative"),
        Index("ix_raw_bars_symbol_tf_source_time", "symbol_id", "timeframe", "source_timestamp"),
    )


class CleanBar(Base):
    __tablename__ = "clean_bars"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_raw_bar_id: Mapped[int] = mapped_column(
        ForeignKey("raw_bars.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    symbol_id: Mapped[int] = mapped_column(ForeignKey("symbols.id", ondelete="RESTRICT"), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(3), nullable=False)
    bar_time_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    open: Mapped[float] = mapped_column(Numeric(24, 12), nullable=False)
    high: Mapped[float] = mapped_column(Numeric(24, 12), nullable=False)
    low: Mapped[float] = mapped_column(Numeric(24, 12), nullable=False)
    close: Mapped[float] = mapped_column(Numeric(24, 12), nullable=False)
    tick_volume: Mapped[int | None] = mapped_column(BigInteger)
    spread_points: Mapped[int | None] = mapped_column(Integer)
    cleaning_version: Mapped[str] = mapped_column(String(64), nullable=False)
    time_normalization_version: Mapped[str] = mapped_column(String(64), nullable=False)
    quality_flags: Mapped[list[str]] = mapped_column(JSON_VALUE, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    symbol: Mapped[Symbol] = relationship(back_populates="clean_bars")

    __table_args__ = (
        UniqueConstraint("symbol_id", "timeframe", "bar_time_utc", "cleaning_version", name="uq_clean_bars_versioned"),
        CheckConstraint("timeframe IN ('M1', 'M5', 'H1')", name="ck_clean_bars_timeframe"),
        CheckConstraint("high >= low AND high >= open AND high >= close", name="ck_clean_bars_high_valid"),
        CheckConstraint("low <= open AND low <= close", name="ck_clean_bars_low_valid"),
        CheckConstraint("tick_volume IS NULL OR tick_volume >= 0", name="ck_clean_bars_tick_volume_nonnegative"),
        CheckConstraint("spread_points IS NULL OR spread_points >= 0", name="ck_clean_bars_spread_nonnegative"),
        Index("ix_clean_bars_symbol_tf_time", "symbol_id", "timeframe", "bar_time_utc"),
    )


class Experiment(Base):
    __tablename__ = "experiments"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    hypothesis_id: Mapped[str] = mapped_column(String(128), nullable=False)
    trial_family_id: Mapped[str] = mapped_column(String(128), nullable=False)
    trial_index: Mapped[int] = mapped_column(Integer, nullable=False)
    holding_horizon_seconds: Mapped[int | None] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    git_commit: Mapped[str] = mapped_column(String(64), nullable=False)
    data_snapshot_id: Mapped[str] = mapped_column(String(128), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    prereg_hash: Mapped[str | None] = mapped_column(String(64))
    seed: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="QUEUED")
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON_VALUE, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    results: Mapped[list[ExperimentResult]] = relationship(back_populates="experiment", cascade="save-update, merge")

    __table_args__ = (
        CheckConstraint("status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED')", name="ck_experiments_status"),
        CheckConstraint("trial_index > 0", name="ck_experiments_trial_index_positive"),
        CheckConstraint(
            "holding_horizon_seconds IS NULL OR holding_horizon_seconds > 0", name="ck_experiments_horizon_positive"
        ),
        UniqueConstraint("trial_family_id", "trial_index", name="uq_experiments_trial_family_index"),
        Index("ix_experiments_created_at", "created_at"),
    )


class ExperimentResult(Base):
    __tablename__ = "results"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiments.id", ondelete="RESTRICT"), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(128), nullable=False)
    split_name: Mapped[str] = mapped_column(String(32), nullable=False)
    cost_scenario: Mapped[str] = mapped_column(String(16), nullable=False)
    metric_value: Mapped[float | None] = mapped_column(Numeric(28, 12))
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON_VALUE, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    experiment: Mapped[Experiment] = relationship(back_populates="results")

    __table_args__ = (
        CheckConstraint("cost_scenario IN ('1x', '1.5x', '2x', '3x', 'break_even')", name="ck_results_cost_scenario"),
        UniqueConstraint(
            "experiment_id", "metric_name", "split_name", "cost_scenario", name="uq_results_metric_split_cost"
        ),
        Index("ix_results_experiment", "experiment_id"),
    )


class IngestionRun(Base):
    """Audit record for a bounded, read-only source-data pull."""

    __tablename__ = "ingestion_runs"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source_name: Mapped[str] = mapped_column(String(64), nullable=False)
    broker: Mapped[str | None] = mapped_column(String(128))
    server: Mapped[str | None] = mapped_column(String(128))
    symbol_name: Mapped[str] = mapped_column(String(64), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(3), nullable=False)
    request_from_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_to_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rows_received: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    rows_inserted: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    rows_duplicate: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error_summary: Mapped[str | None] = mapped_column(String(2000))
    source_metadata: Mapped[dict[str, Any]] = mapped_column(JSON_VALUE, nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("timeframe IN ('M1', 'M5', 'H1')", name="ck_ingestion_runs_timeframe"),
        CheckConstraint("status IN ('RUNNING', 'SUCCEEDED', 'PARTIAL', 'FAILED')", name="ck_ingestion_runs_status"),
        CheckConstraint(
            "rows_received >= 0 AND rows_inserted >= 0 AND rows_duplicate >= 0", name="ck_ingestion_counts_nonnegative"
        ),
        CheckConstraint(
            "request_from_utc IS NULL OR request_to_utc IS NULL OR request_from_utc < request_to_utc",
            name="ck_ingestion_range_order",
        ),
        Index("ix_ingestion_runs_symbol_tf_started", "symbol_name", "timeframe", "started_at"),
    )


class DataSnapshot(Base):
    """Content-addressed data manifest used to reproduce an experiment."""

    __tablename__ = "data_snapshots"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON_VALUE, nullable=False)
    row_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("row_count >= 0", name="ck_data_snapshots_row_count_nonnegative"),
        CheckConstraint("manifest_sha256 ~ '^[0-9a-f]{64}$'", name="ck_data_snapshots_sha256_format"),
    )


class CostModelVersion(Base):
    """Versioned explicit costs; values remain assumptions until verified."""

    __tablename__ = "cost_model_versions"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON_VALUE, nullable=False)
    parameter_status: Mapped[dict[str, Any]] = mapped_column(JSON_VALUE, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (CheckConstraint("config_hash ~ '^[0-9a-f]{64}$'", name="ck_cost_model_hash_format"),)


class ExperimentEvent(Base):
    """Append-only audit events for experiment lifecycle transitions."""

    __tablename__ = "experiment_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiments.id", ondelete="RESTRICT"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str | None] = mapped_column(String(16))
    details: Mapped[dict[str, Any]] = mapped_column(JSON_VALUE, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_experiment_events_experiment_id", "experiment_id", "id"),)
