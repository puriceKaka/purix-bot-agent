"""Add ingestion provenance, immutable snapshots, cost versions, and trial horizons.

Revision ID: 0002_audit_provenance
Revises: 0001_initial_schema
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_audit_provenance"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint("ck_symbols_point_positive", "symbols", "point IS NULL OR point > 0")
    op.create_check_constraint("ck_symbols_tick_size_positive", "symbols", "tick_size IS NULL OR tick_size > 0")
    op.create_check_constraint("ck_symbols_tick_value_nonnegative", "symbols", "tick_value IS NULL OR tick_value >= 0")
    op.create_check_constraint("ck_symbols_volume_min_positive", "symbols", "volume_min IS NULL OR volume_min > 0")
    op.create_check_constraint("ck_symbols_volume_step_positive", "symbols", "volume_step IS NULL OR volume_step > 0")
    op.create_check_constraint("ck_symbols_volume_max_positive", "symbols", "volume_max IS NULL OR volume_max > 0")
    op.create_check_constraint(
        "ck_symbols_volume_bounds_order",
        "symbols",
        "volume_min IS NULL OR volume_max IS NULL OR volume_min <= volume_max",
    )
    op.create_check_constraint(
        "ck_raw_bars_real_volume_nonnegative", "raw_bars", "real_volume IS NULL OR real_volume >= 0"
    )
    op.create_check_constraint(
        "ck_raw_bars_spread_nonnegative", "raw_bars", "spread_points IS NULL OR spread_points >= 0"
    )
    op.create_check_constraint(
        "ck_clean_bars_tick_volume_nonnegative", "clean_bars", "tick_volume IS NULL OR tick_volume >= 0"
    )
    op.create_check_constraint(
        "ck_clean_bars_spread_nonnegative", "clean_bars", "spread_points IS NULL OR spread_points >= 0"
    )

    op.create_table(
        "ingestion_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source_name", sa.String(64), nullable=False),
        sa.Column("broker", sa.String(128)),
        sa.Column("server", sa.String(128)),
        sa.Column("symbol_name", sa.String(64), nullable=False),
        sa.Column("timeframe", sa.String(3), nullable=False),
        sa.Column("request_from_utc", sa.DateTime(timezone=True)),
        sa.Column("request_to_utc", sa.DateTime(timezone=True)),
        sa.Column("rows_received", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("rows_inserted", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("rows_duplicate", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error_summary", sa.String(2000)),
        sa.Column("source_metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("timeframe IN ('M1', 'M5', 'H1')", name="ck_ingestion_runs_timeframe"),
        sa.CheckConstraint("status IN ('RUNNING', 'SUCCEEDED', 'PARTIAL', 'FAILED')", name="ck_ingestion_runs_status"),
        sa.CheckConstraint(
            "rows_received >= 0 AND rows_inserted >= 0 AND rows_duplicate >= 0", name="ck_ingestion_counts_nonnegative"
        ),
        sa.CheckConstraint(
            "request_from_utc IS NULL OR request_to_utc IS NULL OR request_from_utc < request_to_utc",
            name="ck_ingestion_range_order",
        ),
    )
    op.create_index("ix_ingestion_runs_symbol_tf_started", "ingestion_runs", ["symbol_name", "timeframe", "started_at"])
    op.add_column("raw_bars", sa.Column("ingestion_run_id", postgresql.UUID(as_uuid=True)))
    op.create_foreign_key(
        "fk_raw_bars_ingestion_run_id_ingestion_runs",
        "raw_bars",
        "ingestion_runs",
        ["ingestion_run_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.create_table(
        "data_snapshots",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("manifest_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("manifest", postgresql.JSONB(), nullable=False),
        sa.Column("row_count", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("row_count >= 0", name="ck_data_snapshots_row_count_nonnegative"),
        sa.CheckConstraint("manifest_sha256 ~ '^[0-9a-f]{64}$'", name="ck_data_snapshots_sha256_format"),
    )
    op.create_table(
        "cost_model_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("config_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("parameters", postgresql.JSONB(), nullable=False),
        sa.Column("parameter_status", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("config_hash ~ '^[0-9a-f]{64}$'", name="ck_cost_model_hash_format"),
    )

    op.add_column("experiments", sa.Column("trial_family_id", sa.String(128)))
    op.add_column("experiments", sa.Column("trial_index", sa.Integer()))
    op.add_column("experiments", sa.Column("holding_horizon_seconds", sa.Integer()))
    op.execute("UPDATE experiments SET trial_family_id = 'legacy:' || id::text, trial_index = 1")
    op.alter_column("experiments", "trial_family_id", nullable=False)
    op.alter_column("experiments", "trial_index", nullable=False)
    op.create_check_constraint("ck_experiments_trial_index_positive", "experiments", "trial_index > 0")
    op.create_check_constraint(
        "ck_experiments_horizon_positive",
        "experiments",
        "holding_horizon_seconds IS NULL OR holding_horizon_seconds > 0",
    )
    op.create_unique_constraint("uq_experiments_trial_family_index", "experiments", ["trial_family_id", "trial_index"])

    op.create_table(
        "experiment_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "experiment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("experiments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("from_status", sa.String(16)),
        sa.Column("to_status", sa.String(16)),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_experiment_events_experiment_id", "experiment_events", ["experiment_id", "id"])

    op.execute(
        """
        CREATE FUNCTION purix_reject_audit_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only; UPDATE and DELETE are forbidden', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for table in ("clean_bars", "data_snapshots", "cost_model_versions", "experiment_events", "results"):
        op.execute(
            f"CREATE TRIGGER trg_{table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION purix_reject_audit_mutation()"
        )


def downgrade() -> None:
    for table in ("clean_bars", "data_snapshots", "cost_model_versions", "experiment_events", "results"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS purix_reject_audit_mutation()")
    for name, table in (
        ("ck_clean_bars_spread_nonnegative", "clean_bars"),
        ("ck_clean_bars_tick_volume_nonnegative", "clean_bars"),
        ("ck_raw_bars_spread_nonnegative", "raw_bars"),
        ("ck_raw_bars_real_volume_nonnegative", "raw_bars"),
        ("ck_symbols_volume_bounds_order", "symbols"),
        ("ck_symbols_volume_max_positive", "symbols"),
        ("ck_symbols_volume_step_positive", "symbols"),
        ("ck_symbols_volume_min_positive", "symbols"),
        ("ck_symbols_tick_value_nonnegative", "symbols"),
        ("ck_symbols_tick_size_positive", "symbols"),
        ("ck_symbols_point_positive", "symbols"),
    ):
        op.drop_constraint(name, table, type_="check")
    op.drop_index("ix_experiment_events_experiment_id", table_name="experiment_events")
    op.drop_table("experiment_events")
    op.drop_constraint("uq_experiments_trial_family_index", "experiments", type_="unique")
    op.drop_constraint("ck_experiments_horizon_positive", "experiments", type_="check")
    op.drop_constraint("ck_experiments_trial_index_positive", "experiments", type_="check")
    op.drop_column("experiments", "holding_horizon_seconds")
    op.drop_column("experiments", "trial_index")
    op.drop_column("experiments", "trial_family_id")
    op.drop_table("cost_model_versions")
    op.drop_table("data_snapshots")
    op.drop_constraint("fk_raw_bars_ingestion_run_id_ingestion_runs", "raw_bars", type_="foreignkey")
    op.drop_column("raw_bars", "ingestion_run_id")
    op.drop_index("ix_ingestion_runs_symbol_tf_started", table_name="ingestion_runs")
    op.drop_table("ingestion_runs")
