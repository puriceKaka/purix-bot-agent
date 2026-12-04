import pytest
from fastapi.testclient import TestClient

from api import db
from api.main import app as api_app
from api.schemas import ExperimentCreate

client = TestClient(api_app)


def test_health_reports_database_not_configured(monkeypatch) -> None:
    monkeypatch.setattr(db, "engine", None)
    monkeypatch.setattr(db, "SessionFactory", None)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["db_reachable"] is False
    assert response.json()["data_status"] == "not_connected"


def test_health_works_with_vercel_api_prefix(monkeypatch) -> None:
    monkeypatch.setattr(db, "engine", None)
    monkeypatch.setattr(db, "SessionFactory", None)

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["data_status"] == "not_connected"


def test_backend_root_and_favicon_requests_do_not_404() -> None:
    root_response = client.get("/")
    api_root_response = client.get("/api")
    favicon_ico_response = client.get("/favicon.ico")
    favicon_png_response = client.get("/favicon.png")

    assert root_response.status_code == 200
    assert root_response.json()["service"] == "PURIX Research API"
    assert api_root_response.status_code == 200
    assert favicon_ico_response.status_code == 204
    assert favicon_png_response.status_code == 204


def test_symbols_are_empty_when_database_is_not_configured(monkeypatch) -> None:
    monkeypatch.setattr(db, "SessionFactory", None)

    response = client.get("/symbols")

    assert response.status_code == 200
    assert response.json() == {"data_status": "not_connected", "symbols": []}


def test_bars_reject_naive_timestamps() -> None:
    response = client.get("/bars", params={"symbol": "EURUSD", "from": "2025-01-01T00:00:00"})

    assert response.status_code == 422
    assert "explicit timezone offset" in response.json()["detail"]


def test_bars_reject_reversed_date_range() -> None:
    response = client.get(
        "/bars",
        params={
            "symbol": "EURUSD",
            "from": "2025-02-01T00:00:00Z",
            "to": "2025-01-01T00:00:00Z",
        },
    )

    assert response.status_code == 422
    assert "earlier" in response.json()["detail"]


def test_experiment_requires_explicit_trial_family_and_valid_horizon() -> None:
    data = {
        "hypothesis_id": "horizon-test",
        "trial_family_id": "family-001",
        "trial_index": 1,
        "holding_horizon_seconds": 1800,
        "name": "30 minute candidate",
        "git_commit": "abc123",
        "data_snapshot_id": "snapshot-001",
        "config_hash": "a" * 64,
        "prereg_hash": "b" * 64,
        "seed": 7,
        "config_json": {"horizon_seconds": 1800},
    }
    candidate = ExperimentCreate.model_validate(data)
    assert candidate.holding_horizon_seconds == 1800

    data["holding_horizon_seconds"] = 0
    with pytest.raises(ValueError):
        ExperimentCreate.model_validate(data)
