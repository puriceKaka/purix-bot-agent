"""Vercel FastAPI entrypoint for the backend service."""

from __future__ import annotations

import sys
from pathlib import Path

source_dir = Path(__file__).resolve().parent / "src"
sys.path.insert(0, str(source_dir))

from api.main import app  # noqa: E402

__all__ = ["app"]
