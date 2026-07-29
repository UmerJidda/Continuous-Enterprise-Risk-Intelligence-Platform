"""
Database session factory and engine configuration.

Uses SQLAlchemy 2.0 async engine pattern.  The DATABASE_URL environment
variable must be set before importing this module in production.
"""

from __future__ import annotations

import os
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker, Session


def _get_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL environment variable is not set. "
            "Set it to a PostgreSQL connection string, e.g. "
            "postgresql+psycopg2://user:pass@localhost:5432/cerip"
        )
    return url


def get_engine() -> Engine:
    """Create and return a synchronous SQLAlchemy engine."""
    return create_engine(
        _get_database_url(),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        echo=False,
    )


# Module-level engine and session factory, initialised lazily.
# Call init_db() during application startup.
_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def init_db() -> None:
    """Initialise the engine and session factory. Call once at startup."""
    global _engine, _SessionLocal
    _engine = get_engine()
    _SessionLocal = sessionmaker(bind=_engine, autocommit=False, autoflush=False)


def get_session() -> Session:
    """
    Return a new database session.

    Caller is responsible for closing it.  In FastAPI, use the
    get_db() dependency below instead.
    """
    if _SessionLocal is None:
        raise RuntimeError("Database not initialised. Call init_db() first.")
    return _SessionLocal()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a session, commits on success, rolls back on error."""
    db = get_session()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
