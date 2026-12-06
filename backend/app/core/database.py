from collections.abc import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    """Base declarative class for all Synaphex ORM models."""


def get_engine() -> Engine:
    """Return a SQLAlchemy engine configured for PostgreSQL, or raise if unconfigured."""
    if not settings.DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set DATABASE_URL in backend/.env before accessing the database."
        )
    global _engine
    if _engine is None:
        _engine = create_engine(
            settings.DATABASE_URL,
            pool_pre_ping=True,
        )
    return _engine


_engine: Engine | None = (
    create_engine(settings.DATABASE_URL, pool_pre_ping=True)
    if settings.DATABASE_URL
    else None
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=_engine,
)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a scoped SQLAlchemy session."""
    active_engine = get_engine()
    session_factory = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=active_engine,
    )
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
