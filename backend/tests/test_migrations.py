"""PostgreSQL-only checks: migrations, schema drift and database-level guarantees.

Skipped unless ``TEST_DATABASE_URL`` points at a dedicated PostgreSQL test database.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from app.db.migrations import (
    MIGRATION_COMPARE_OPTIONS,
    current_revisions,
    expected_heads,
    is_at_head,
    run_alembic,
)
from app.models import Base


def test_migrations_round_trip_and_match_models(postgres_engine: Engine) -> None:
    with postgres_engine.begin() as connection:
        run_alembic(connection, "downgrade", "base")
    with postgres_engine.connect() as connection:
        remaining = set(inspect(connection).get_table_names()) - {"alembic_version"}
        assert remaining == set(), f"downgrade left tables behind: {remaining}"

    with postgres_engine.begin() as connection:
        run_alembic(connection, "upgrade", "head")

    with postgres_engine.connect() as connection:
        assert current_revisions(connection) == expected_heads()
        assert is_at_head(connection)
        context = MigrationContext.configure(connection, opts=MIGRATION_COMPARE_OPTIONS)
        drift = compare_metadata(context, Base.metadata)
        assert drift == [], f"models and migrations differ: {drift}"


def test_required_extensions_are_installed(postgres_engine: Engine) -> None:
    with postgres_engine.connect() as connection:
        installed = set(connection.scalars(text("SELECT extname FROM pg_extension")))
    assert "citext" in installed


def test_audit_log_is_append_only(postgres_engine: Engine) -> None:
    with postgres_engine.connect() as connection:
        transaction = connection.begin()
        try:
            audit_id = uuid4()
            connection.execute(
                text(
                    "INSERT INTO audit_logs (id, action, entity_type) "
                    "VALUES (:id, 'test.event', 'test')"
                ),
                {"id": audit_id},
            )
            savepoint = connection.begin_nested()
            with pytest.raises(DBAPIError):
                connection.execute(
                    text("UPDATE audit_logs SET action = 'tampered' WHERE id = :id"),
                    {"id": audit_id},
                )
            savepoint.rollback()
            with pytest.raises(DBAPIError):
                connection.execute(text("DELETE FROM audit_logs WHERE id = :id"), {"id": audit_id})
        finally:
            transaction.rollback()


def test_email_is_case_insensitive_unique(postgres_engine: Engine) -> None:
    with postgres_engine.connect() as connection:
        transaction = connection.begin()
        try:
            insert = text(
                "INSERT INTO users (email, password_hash, full_name) VALUES (:email, 'x', 'Test')"
            )
            connection.execute(insert, {"email": "Case@Example.com"})
            with pytest.raises(DBAPIError):
                connection.execute(insert, {"email": "case@example.COM"})
        finally:
            transaction.rollback()
