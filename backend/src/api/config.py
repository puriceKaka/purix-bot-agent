"""Runtime configuration for the PURIX API."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env")


def database_url() -> str | None:
    """Return the private database URL, if configured in the environment."""
    return os.getenv("DATABASE_URL") or None


def allowed_origins() -> list[str]:
    """Return exact browser origins allowed to call the API, if configured."""
    return [origin.strip().rstrip("/") for origin in os.getenv("API_ALLOWED_ORIGINS", "").split(",") if origin.strip()]
