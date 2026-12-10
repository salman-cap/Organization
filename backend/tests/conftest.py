"""Shared test fixtures.

Database tests run against **PostgreSQL** when ``TEST_DATABASE_URL`` is set (CI and the
Docker Compose ``db`` service), using the real Alembic migrations. Without it they fall
back to in-memory SQLite built from the models, which is fast but cannot exercise
PostgreSQL features (citext, triggers, migrations). Tests that need PostgreSQL use the
``postgres_engine`` fixture and are skipped when it is unavailable.

The test database must be dedicated to tests: migrations are applied to it and the
migration round-trip test downgrades it to an empty schema.
"""

from __future__ import annotations

import os
from collections.abc import Generator

# Settings are read at import time, so set test values before any app module is imported.
# A 32+ byte key avoids exercising the insecure built-in default (and PyJWT's warning).
os.environ.setdefault("JWT_SECRET_KEY", "test-only-jwt-secret-key-0123456789abcdef")
os.environ.setdefault("ENVIRONMENT", "test")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.migrations import run_alembic
from app.models import Base

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def postgres_engine() -> Generator[Engine, None, None]:
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set; PostgreSQL-only test skipped.")
    engine = create_engine(TEST_DATABASE_URL)
    with engine.begin() as connection:
        run_alembic(connection, "upgrade", "head")
    yield engine
    engine.dispose()


@pytest.fixture
def pg(
    postgres_engine: Engine, session_factory: sessionmaker[Session]
) -> Generator[Session, None, None]:
    """A session on the PostgreSQL test database; the test is skipped without one.

    For schema tests that rely on database behaviour SQLite does not have: enforced foreign
    keys, ``ON DELETE`` rules, generated ``tsvector`` columns and ``citext``.
    """
    with session_factory() as session:
        yield session


@pytest.fixture
def session_factory(request: pytest.FixtureRequest) -> Generator[sessionmaker[Session], None, None]:
    """A sessionmaker whose writes are discarded after the test.

    PostgreSQL: one outer transaction per test; application ``commit()`` calls only release
    savepoints, so everything is rolled back at teardown (audit rows included, which the
    append-only trigger would otherwise block us from deleting).
    """
    if TEST_DATABASE_URL:
        engine: Engine = request.getfixturevalue("postgres_engine")
        connection = engine.connect()
        transaction = connection.begin()
        yield sessionmaker(
            bind=connection,
            join_transaction_mode="create_savepoint",
            autoflush=False,
            expire_on_commit=False,
        )
        transaction.rollback()
        connection.close()
    else:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        engine.dispose()
