"""BE-10: gaps found by the security pass against plan §6."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.html_sanitizer import sanitize_html
from app.models import AuditLog
from app.schemas.settings import FooterLink
from tests.helpers import csrf_headers, login


def test_failed_logins_are_audited_without_changing_the_response(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    wrong = login(client, "admin@savexa.com", "nope-nope-nope")
    unknown = login(client, "ghost@savexa.com", "nope-nope-nope")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    with session_factory() as session:
        rows = session.scalars(select(AuditLog).where(AuditLog.action == "auth.login_failed")).all()
        found = {(r.metadata_json or {}).get("reason"): r for r in rows}
        assert set(found) == {"bad_password", "unknown_account"}
        assert found["unknown_account"].entity_id is None
        assert all(r.actor_id is None for r in rows)
        assert "nope" not in str([r.metadata_json for r in rows])


def test_oversized_json_body_is_413(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "max_request_body_bytes", 200)
    response = client.post("/api/v1/auth/login", json={"email": "a@b.co", "password": "x" * 500})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_chunked_body_without_content_length_is_capped(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def chunks() -> Iterator[bytes]:
        yield b'{"name": "'
        for _ in range(20):
            yield b"x" * 100
        yield b'"}'

    assert login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    monkeypatch.setattr(settings, "max_request_body_bytes", 200)
    response = client.post(
        "/api/v1/admin/services",
        content=chunks(),
        headers={**csrf_headers(client), "content-type": "application/json"},
    )
    assert response.status_code == 413, response.text


@pytest.mark.parametrize("href", ["/\\evil.example", "\\\\evil.example", "/\n/evil.example"])
def test_sanitiser_rejects_disguised_external_links(href: str) -> None:
    assert sanitize_html(f'<a href="{href}">x</a>') == "<a>x</a>"


@pytest.mark.parametrize("href", ["/\\evil.example", "/\t/evil.example", "/a b"])
def test_settings_links_reject_disguised_external_links(href: str) -> None:
    with pytest.raises(ValueError):
        FooterLink(label="x", href=href)
