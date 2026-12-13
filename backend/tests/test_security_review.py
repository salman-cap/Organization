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

MISSING = "00000000-0000-0000-0000-000000000001"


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


def test_request_models_reject_unknown_fields(client: TestClient) -> None:
    """Plan §6 asks for strict input models; the public form is the one documented exception."""
    bad = {"email": "admin@savexa.com", "password": "TestPass123!", "is_admin": True}
    response = client.post("/api/v1/auth/login", json=bad)
    assert response.status_code == 422
    assert any(d["field"].endswith("is_admin") for d in response.json()["error"]["details"])
    assert login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    headers = csrf_headers(client)
    for method, url, body in [
        (
            "POST",
            "/api/v1/admin/users",
            {"email": "x@y.co", "full_name": "X", "role": "editor", "x": 1},
        ),
        ("PATCH", f"/api/v1/admin/inquiries/{MISSING}", {"status": "new", "x": 1}),
        ("POST", f"/api/v1/admin/inquiries/{MISSING}/notes", {"body": "n", "x": 1}),
        ("PATCH", f"/api/v1/admin/media/{MISSING}", {"alt_text": "a", "x": 1}),
    ]:
        assert client.request(method, url, json=body, headers=headers).status_code == 422, url


def test_account_flagged_to_change_password_is_locked_out_of_the_admin_api(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    from app.models import User

    with session_factory() as session:
        user = session.scalars(select(User).where(User.email == "admin@savexa.com")).one()
        user.must_change_password = True
        session.commit()
    assert login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    headers = csrf_headers(client)

    blocked = client.get("/api/v1/admin/services", headers=headers)
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "password_change_required"
    # The account can still learn why, and fix it.
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["data"]["user"]["must_change_password"] is True
    weak = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "TestPass123!", "new_password": "short"},
        headers=headers,
    )
    assert weak.status_code == 422
    changed = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "TestPass123!", "new_password": "A-much-longer-password-1"},
        headers=headers,
    )
    assert changed.status_code == 200, changed.text
    client.cookies.clear()
    assert login(client, "admin@savexa.com", "A-much-longer-password-1").status_code == 200
    assert client.get("/api/v1/admin/services", headers=csrf_headers(client)).status_code == 200
