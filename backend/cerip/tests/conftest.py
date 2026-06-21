"""
Pytest fixtures.

Database tests use an in-memory SQLite database so they run without a
real PostgreSQL instance.  SQLite does not support all PostgreSQL-specific
types (JSONB, UUID), so we override the column types for testing.

ORM tests import the same ORM models and Alembic migrations work only
against the real PostgreSQL schema — unit tests here target the Python
logic layer (repositories and service), not the migration DDL.
"""

from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker, Session

from cerip.persistence.orm import Base


@pytest.fixture(scope="function")
def db_engine() -> Generator[Engine, None, None]:
    """
    In-memory SQLite engine with the CERIP schema created from ORM metadata.

    SQLite is used here to keep unit tests dependency-free.  The integration
    tests (not in this sprint) run against a real PostgreSQL instance via
    the DATABASE_URL environment variable.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )

    # SQLite foreign key enforcement is off by default.
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_conn, _):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture(scope="function")
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    """Provide a transactional session that rolls back after each test."""
    connection = db_engine.connect()
    transaction = connection.begin()
    session = sessionmaker(bind=connection, autocommit=False, autoflush=False)()

    yield session

    session.close()
    transaction.rollback()
    connection.close()
