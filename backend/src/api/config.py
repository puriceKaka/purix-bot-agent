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
