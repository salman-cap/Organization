from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_db
from app.db.migrations import expected_heads
from app.main import app


@pytest.fixture
def client(session_factory: sessionmaker[Session]) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _stamp_head(session_factory: sessionmaker[Session]) -> None:
    """Make the SQLite fallback DB look migrated (PostgreSQL is already at head)."""
    with session_factory() as session:
        session.execute(
            text("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL)")
        )
        session.execute(text("DELETE FROM alembic_version"))
        for head in expected_heads():
            session.execute(text("INSERT INTO alembic_version VALUES (:v)"), {"v": head})
        session.commit()


def test_liveness_does_not_need_database() -> None:
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"data": {"status": "ok"}}


def test_ready_when_database_is_at_migration_head(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    _stamp_head(session_factory)

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json()["data"] == {
        "status": "ready",
        "checks": {"database": "ok", "migrations": "ok"},
    }


def test_not_ready_when_migrations_are_pending(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        session.execute(
            text("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL)")
        )
        session.execute(text("DELETE FROM alembic_version"))
        session.execute(text("INSERT INTO alembic_version VALUES ('0001_identity')"))
        session.commit()

    response = client.get("/health/ready")

    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "service_unavailable"
    assert error["details"]["checks"] == {"database": "ok", "migrations": "pending"}


def test_not_ready_when_database_is_unreachable() -> None:
    class BrokenSession:
        def connection(self) -> None:
            raise OperationalError(
                "SELECT 1", {}, Exception("password=secret host=db.internal")
            )

    def broken_db() -> Generator[BrokenSession, None, None]:
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken_db
    try:
        response = TestClient(app).get("/health/ready")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json()["error"]["details"]["checks"]["database"] == "unavailable"
    # Connection error text must never reach the client.
    assert "secret" not in response.text
    assert "db.internal" not in response.text


def test_public_site_route() -> None:
    response = TestClient(app).get("/api/v1/public/site")
    assert response.status_code == 200
    payload = response.json()
    assert "data" in payload
    assert payload["data"]["name"] == "Savexa"
