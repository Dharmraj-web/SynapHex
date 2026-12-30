from collections.abc import Generator
import logging
from typing import Any

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base declarative class for all Synaphex ORM models."""


def _build_engine(db_url: str) -> Engine:
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if not db_url.startswith("sqlite"):
        kwargs.update(
            {
                "pool_size": max(2, settings.DB_POOL_SIZE),
                "max_overflow": max(0, settings.DB_MAX_OVERFLOW),
                "pool_recycle": 1800,
            }
        )
    return create_engine(db_url, **kwargs)


_engine: Engine | None = (
    _build_engine(settings.DATABASE_URL) if settings.DATABASE_URL else None
)


def get_engine() -> Engine:
    """Return a SQLAlchemy engine configured for PostgreSQL, or raise if unconfigured."""
    if not settings.DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set DATABASE_URL in backend/.env before accessing the database."
        )
    global _engine, SessionLocal
    if _engine is None:
        _engine = _build_engine(settings.DATABASE_URL)
        SessionLocal = sessionmaker(
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
            bind=_engine,
        )
    return _engine


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    bind=_engine,
)


def warm_db_pool() -> bool:
    """Pre-warm the SQLAlchemy connection pool on startup to eliminate cold handshake latency."""
    if not settings.DATABASE_URL:
        return False
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.warning("Database pool warm-up skipped: %s", exc)
        return False


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a scoped SQLAlchemy session."""
    if _engine is None:
        get_engine()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
