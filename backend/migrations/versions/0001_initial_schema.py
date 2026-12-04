"""Create immutable market-data and experiment-registry schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "symbols",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("canonical_name", sa.String(32), nullable=False),
        sa.Column("broker_symbol", sa.String(64)),
        sa.Column("broker", sa.String(128)),
        sa.Column("server", sa.String(128)),
        sa.Column("base_currency", sa.String(12)),
        sa.Column("quote_currency", sa.String(12)),
        sa.Column("digits", sa.Integer()),
        sa.Column("point", sa.Numeric(24, 12)),
        sa.Column("contract_size", sa.Numeric(24, 8)),
        sa.Column("tick_size", sa.Numeric(24, 12)),
        sa.Column("tick_value", sa.Numeric(24, 8)),
        sa.Column("volume_min", sa.Numeric(18, 8)),
        sa.Column("volume_step", sa.Numeric(18, 8)),
        sa.Column("volume_max", sa.Numeric(18, 8)),
        sa.Column("spread_floating", sa.Boolean()),
        sa.Column("specification_status", sa.String(16), nullable=False, server_default="UNVERIFIED"),
        sa.Column("specification_observed_at", sa.DateTime(timezone=True)),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("specification_status IN ('VERIFIED', 'UNVERIFIED')", name="ck_symbols_spec_status"),
        sa.CheckConstraint("digits IS NULL OR digits >= 0", name="ck_symbols_digits_nonnegative"),
        sa.UniqueConstraint("canonical_name", name="uq_symbols_canonical_name"),
    )
    op.create_table(
        "raw_bars",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("symbol_id", sa.Integer(), sa.ForeignKey("symbols.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("timeframe", sa.String(3), nullable=False),
        sa.Column(
            "source_timestamp",
            sa.BigInteger(),
            nullable=False,
            comment="Original source epoch; interpretation is recorded separately",
        ),
        sa.Column("source_timezone", sa.String(64)),
        sa.Column("normalized_time_utc", sa.DateTime(timezone=True)),
        sa.Column("time_status", sa.String(16), nullable=False, server_default="UNVERIFIED"),
        sa.Column("open", sa.Numeric(24, 12), nullable=False),
        sa.Column("high", sa.Numeric(24, 12), nullable=False),
        sa.Column("low", sa.Numeric(24, 12), nullable=False),
        sa.Column("close", sa.Numeric(24, 12), nullable=False),
        sa.Column("tick_volume", sa.BigInteger()),
        sa.Column(
            "spread_points", sa.Integer(), comment="Copied source spread; units remain broker-specific until verified"
        ),
        sa.Column("real_volume", sa.BigInteger()),
        sa.Column("price_basis", sa.String(16), nullable=False, server_default="UNVERIFIED"),
        sa.Column("source_name", sa.String(64), nullable=False, server_default="MT5"),
        sa.Column("snapshot_id", sa.String(128)),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("timeframe IN ('M1', 'M5', 'H1')", name="ck_raw_bars_timeframe"),
        sa.CheckConstraint("time_status IN ('VERIFIED', 'UNVERIFIED')", name="ck_raw_bars_time_status"),
        sa.CheckConstraint("price_basis IN ('BID', 'ASK', 'MID', 'UNVERIFIED')", name="ck_raw_bars_price_basis"),
        sa.CheckConstraint("high >= low AND high >= open AND high >= close", name="ck_raw_bars_high_valid"),
        sa.CheckConstraint("low <= open AND low <= close", name="ck_raw_bars_low_valid"),
        sa.CheckConstraint("tick_volume IS NULL OR tick_volume >= 0", name="ck_raw_bars_tick_volume_nonnegative"),
        sa.UniqueConstraint("symbol_id", "timeframe", "source_timestamp", "source_name", name="uq_raw_bars_source_bar"),
    )
    op.create_index("ix_raw_bars_symbol_tf_source_time", "raw_bars", ["symbol_id", "timeframe", "source_timestamp"])

    op.create_table(
        "clean_bars",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "source_raw_bar_id", sa.BigInteger(), sa.ForeignKey("raw_bars.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("symbol_id", sa.Integer(), sa.ForeignKey("symbols.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("timeframe", sa.String(3), nullable=False),
        sa.Column("bar_time_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("open", sa.Numeric(24, 12), nullable=False),
        sa.Column("high", sa.Numeric(24, 12), nullable=False),
        sa.Column("low", sa.Numeric(24, 12), nullable=False),
        sa.Column("close", sa.Numeric(24, 12), nullable=False),
        sa.Column("tick_volume", sa.BigInteger()),
        sa.Column("spread_points", sa.Integer()),
        sa.Column("cleaning_version", sa.String(64), nullable=False),
        sa.Column("time_normalization_version", sa.String(64), nullable=False),
        sa.Column("quality_flags", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("timeframe IN ('M1', 'M5', 'H1')", name="ck_clean_bars_timeframe"),
        sa.CheckConstraint("high >= low AND high >= open AND high >= close", name="ck_clean_bars_high_valid"),
        sa.CheckConstraint("low <= open AND low <= close", name="ck_clean_bars_low_valid"),
        sa.UniqueConstraint("source_raw_bar_id", name="uq_clean_bars_source_raw"),
        sa.UniqueConstraint(
            "symbol_id", "timeframe", "bar_time_utc", "cleaning_version", name="uq_clean_bars_versioned"
        ),
    )
    op.create_index("ix_clean_bars_symbol_tf_time", "clean_bars", ["symbol_id", "timeframe", "bar_time_utc"])

    op.create_table(
        "experiments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("hypothesis_id", sa.String(128), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("git_commit", sa.String(64), nullable=False),
        sa.Column("data_snapshot_id", sa.String(128), nullable=False),
        sa.Column("config_hash", sa.String(64), nullable=False),
        sa.Column("prereg_hash", sa.String(64)),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="QUEUED"),
        sa.Column("config_json", postgresql.JSONB(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED')", name="ck_experiments_status"),
    )
    op.create_index("ix_experiments_created_at", "experiments", ["created_at"])

    op.create_table(
        "results",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "experiment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("experiments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("metric_name", sa.String(128), nullable=False),
        sa.Column("split_name", sa.String(32), nullable=False),
        sa.Column("cost_scenario", sa.String(16), nullable=False),
        sa.Column("metric_value", sa.Numeric(28, 12)),
        sa.Column("result_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "cost_scenario IN ('1x', '1.5x', '2x', '3x', 'break_even')", name="ck_results_cost_scenario"
        ),
        sa.UniqueConstraint(
            "experiment_id", "metric_name", "split_name", "cost_scenario", name="uq_results_metric_split_cost"
        ),
    )
    op.create_index("ix_results_experiment", "results", ["experiment_id"])

    op.execute(
        """
        CREATE FUNCTION purix_reject_raw_bar_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'raw_bars is append-only; UPDATE and DELETE are forbidden';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_raw_bars_immutable
        BEFORE UPDATE OR DELETE ON raw_bars
        FOR EACH ROW EXECUTE FUNCTION purix_reject_raw_bar_mutation()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_raw_bars_immutable ON raw_bars")
    op.execute("DROP FUNCTION IF EXISTS purix_reject_raw_bar_mutation()")
    op.drop_index("ix_results_experiment", table_name="results")
    op.drop_table("results")
    op.drop_index("ix_experiments_created_at", table_name="experiments")
    op.drop_table("experiments")
    op.drop_index("ix_clean_bars_symbol_tf_time", table_name="clean_bars")
    op.drop_table("clean_bars")
    op.drop_index("ix_raw_bars_symbol_tf_source_time", table_name="raw_bars")
    op.drop_table("raw_bars")
    op.drop_table("symbols")
