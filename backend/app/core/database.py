from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings
from app.core.exceptions import ServiceNotConfiguredError

logger = logging.getLogger(__name__)

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def init_database(settings: Settings | None = None) -> AsyncEngine | None:
    """Initialize the async SQLAlchemy engine if DATABASE_URL is configured."""
    global _engine, _session_factory
    cfg = settings or get_settings()

    if not cfg.is_database_configured:
        logger.warning("DATABASE_URL is not configured; database persistence is unavailable.")
        _engine = None
        _session_factory = None
        return None

    _engine = create_async_engine(
        cfg.database_url,
        echo=cfg.db_echo,
        pool_size=cfg.db_pool_size,
        max_overflow=cfg.db_max_overflow,
        pool_pre_ping=True,
        future=True,
    )
    _session_factory = async_sessionmaker(
        bind=_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    return _engine


async def close_database() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


def get_engine() -> AsyncEngine | None:
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession] | None:
    return _session_factory


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async DB session, or 503 if DB is unconfigured."""
    if _session_factory is None:
        raise ServiceNotConfiguredError("supabase_database", ["DATABASE_URL"])
    async with _session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def check_database_health() -> dict[str, Any]:
    """Verify PostgreSQL connectivity and PostGIS extension availability."""
    if _engine is None:
        return {
            "status": "not_configured",
            "detail": "DATABASE_URL environment variable is not set.",
        }
    try:
        async with _engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            postgis_res = await conn.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'postgis'")
            )
            postgis_version = postgis_res.scalar_one_or_none()
        return {
            "status": "healthy",
            "postgis_version": postgis_version or "not_installed",
        }
    except Exception as exc:
        logger.warning("Database health check failed: %s", exc)
        return {
            "status": "unavailable",
            "detail": str(exc),
        }
