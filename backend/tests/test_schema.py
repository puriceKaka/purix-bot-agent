import pytest
from sqlalchemy import inspect, text

from api import db

pytestmark = pytest.mark.skipif(db.engine is None, reason="DATABASE_URL is not configured")


def test_initial_tables_exist() -> None:
    assert db.engine is not None
    tables = set(inspect(db.engine).get_table_names())
    assert {
        "symbols",
        "raw_bars",
        "clean_bars",
        "experiments",
        "results",
        "ingestion_runs",
        "data_snapshots",
        "cost_model_versions",
        "experiment_events",
    } <= tables


def test_raw_bars_has_update_delete_blocking_trigger() -> None:
    assert db.engine is not None
    with db.engine.connect() as connection:
        trigger = connection.execute(
            text("SELECT tgname FROM pg_trigger WHERE tgrelid = 'raw_bars'::regclass AND NOT tgisinternal")
        ).scalar_one_or_none()
    assert trigger == "trg_raw_bars_immutable"


def test_audit_tables_are_append_only() -> None:
    assert db.engine is not None
    with db.engine.connect() as connection:
        triggers = set(
            connection.execute(
                text(
                    "SELECT tgname FROM pg_trigger WHERE tgrelid IN "
                    "('clean_bars'::regclass, 'data_snapshots'::regclass, 'cost_model_versions'::regclass, "
                    "'experiment_events'::regclass, 'results'::regclass) AND NOT tgisinternal"
                )
            ).scalars()
        )
    assert {
        "trg_clean_bars_append_only",
        "trg_data_snapshots_append_only",
        "trg_cost_model_versions_append_only",
        "trg_experiment_events_append_only",
        "trg_results_append_only",
    } <= triggers
