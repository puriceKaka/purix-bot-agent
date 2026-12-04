"""Runtime configuration for the PURIX API."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env")


def database_url() -> str | None:
    """Return a SQLAlchemy URL using the installed Psycopg 3 driver."""
    value = os.getenv("DATABASE_URL")
    if not value:
        return None
    if value.startswith("postgresql://"):
        return value.replace("postgresql://", "postgresql+psycopg://", 1)
    if value.startswith("postgres://"):
        return value.replace("postgres://", "postgresql+psycopg://", 1)
    return value


def allowed_origins() -> list[str]:
    """Return exact browser origins allowed to call the API, if configured."""
    return [origin.strip().rstrip("/") for origin in os.getenv("API_ALLOWED_ORIGINS", "").split(",") if origin.strip()]
