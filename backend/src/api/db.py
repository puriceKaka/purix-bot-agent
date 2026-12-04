"""Database engine and session helpers. Schema changes are applied with Alembic."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from api.config import database_url


def create_database_engine(url: str | None = None) -> Engine | None:
    resolved_url = url if url is not None else database_url()
    if not resolved_url:
        return None
    connect_args = {"prepare_threshold": None} if resolved_url.startswith("postgresql+psycopg://") else {}
    return create_engine(resolved_url, pool_pre_ping=True, future=True, connect_args=connect_args)


engine = create_database_engine()
SessionFactory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False) if engine else None


def database_is_reachable() -> bool:
    if engine is None:
        return False
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def get_session() -> Generator[Session, None, None]:
    if SessionFactory is None:
        raise RuntimeError("DATABASE_URL is not configured")
    session = SessionFactory()
    try:
        yield session
    finally:
        session.close()
