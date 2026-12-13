"""BE-10: refusal paths and admin operations the phase tests did not reach."""

from __future__ import annotations

from email.message import EmailMessage
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.services import mailer
from tests.factories import make_category, make_media, make_project
from tests.helpers import csrf_headers, login

MISSING = "00000000-0000-0000-0000-000000000001"


def call(client: TestClient, method: str, url: str, **kw: Any):
    return client.request(method, f"/api/v1{url}", headers=csrf_headers(client), **kw)


@pytest.fixture
def admin(client: TestClient) -> TestClient:
    assert login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    return client


def user_id(client: TestClient, email: str) -> str:
    users = call(client, "GET", "/admin/users").json()["data"]
    return next(str(u["id"]) for u in users if u["email"] == email)


# ------------------------------------------------------------------------------ users


def test_invite_refuses_duplicates_and_super_admin(admin: TestClient) -> None:
    body = {"email": "new@savexa.com", "full_name": "New Person", "role": "editor"}
    assert call(admin, "POST", "/admin/users", json=body).status_code == 201
    assert call(admin, "POST", "/admin/users", json=body).status_code == 409
    boss = {**body, "email": "boss@savexa.com", "role": "super_admin"}
    assert call(admin, "POST", "/admin/users", json=boss).status_code == 422


def test_password_reset_refuses_unknown_and_disabled_users(admin: TestClient) -> None:
    assert call(admin, "POST", f"/admin/users/{MISSING}/reset-password").status_code == 404
    editor = user_id(admin, "editor@savexa.com")
    assert (
        call(admin, "PATCH", f"/admin/users/{editor}", json={"is_active": False}).status_code == 200
    )
    assert call(admin, "POST", f"/admin/users/{editor}/reset-password").status_code == 409


def test_user_update_guards(admin: TestClient) -> None:
    me = user_id(admin, "admin@savexa.com")
    editor = user_id(admin, "editor@savexa.com")
    patch = lambda uid, body: call(admin, "PATCH", f"/admin/users/{uid}", json=body)  # noqa: E731
    assert patch(MISSING, {"is_active": True}).status_code == 404
    assert patch(me, {"is_active": False}).status_code == 409  # yourself
    assert patch(me, {"role": "editor"}).status_code == 409  # super admins keep their role
    promoted = patch(editor, {"role": "admin"})
    assert promoted.status_code == 200
    assert patch(editor, {"role": "admin"}).status_code == 200  # no-op


# ------------------------------------------------------------------------- case studies


def test_case_study_list_edit_media_preview_and_delete(
    admin: TestClient, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        category = make_category(session)
        own = make_project(session, category_id=category.id)
        other = make_project(session, category_id=category.id)
        media = make_media(session)
        session.commit()
        own_id, other_id, media_id = str(own.id), str(other.id), str(media.id)

    created = call(
        admin, "POST", "/admin/case-studies", json={"title": "Edge study", "project_id": own_id}
    )
    assert created.status_code == 201, created.text
    base = f"/admin/case-studies/{created.json()['data']['id']}"

    listing = call(admin, "GET", "/admin/case-studies?q=Edge&state=draft&visibility=private")
    assert listing.json()["meta"]["total"] == 1
    assert call(admin, "GET", base).status_code == 200

    patched = call(admin, "PATCH", base, json={"summary": "Done", "slug": "edge-study"})
    assert patched.json()["data"]["slug"] == "edge-study"
    assert call(admin, "PATCH", base, json={"project_id": MISSING}).status_code == 422

    item = {"media_id": media_id, "kind": "screenshot", "caption": "A"}
    assert call(admin, "PUT", f"{base}/media", json={"items": [item]}).status_code == 200
    gone = {**item, "media_id": str(uuid4())}
    assert call(admin, "PUT", f"{base}/media", json={"items": [gone]}).status_code == 422

    related = f"{base}/related-projects"
    assert call(admin, "PUT", related, json={"project_ids": [own_id]}).status_code == 422
    assert call(admin, "PUT", related, json={"project_ids": [MISSING]}).status_code == 422
    assert call(admin, "PUT", related, json={"project_ids": [other_id]}).status_code == 200

    token = call(admin, "POST", f"{base}/preview-token").json()["data"]["token"]
    preview = admin.get(f"/api/v1/public/preview/{token}")
    assert preview.status_code == 200
    # Related and parent projects that are not public stay hidden even in a preview.
    assert other_id not in preview.text and own_id not in preview.text

    assert call(admin, "DELETE", base).status_code in (200, 204)
    assert call(admin, "GET", base).status_code == 404


# ------------------------------------------------------------------------------- mailer


class FakeSMTP:
    sent: list[EmailMessage] = []
    events: list[str] = []

    def __init__(self, host: str, port: int, timeout: int) -> None:
        self.events.append(f"connect {host}:{port}")

    def __enter__(self) -> FakeSMTP:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def starttls(self) -> None:
        self.events.append("tls")

    def login(self, user: str, password: str) -> None:
        self.events.append(f"login {user}")

    def send_message(self, message: EmailMessage) -> None:
        self.sent.append(message)


@pytest.fixture
def smtp(monkeypatch: pytest.MonkeyPatch) -> type[FakeSMTP]:
    FakeSMTP.sent, FakeSMTP.events = [], []
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(settings, "smtp_host", "mail.test")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@savexa.test")
    monkeypatch.setattr(settings, "smtp_username", "mailbox")
    monkeypatch.setattr(settings, "smtp_password", SecretStr("pw"))
    monkeypatch.setattr(settings, "smtp_use_tls", True)
    return FakeSMTP


def test_smtp_mailer_uses_tls_and_login(smtp: type[FakeSMTP]) -> None:
    chosen = mailer.get_mailer()
    assert isinstance(chosen, mailer.SMTPMailer)
    assert chosen.can_deliver_to_user and not chosen.exposes_action_link
    chosen.send_action_link("a@b.co", "Reset", "https://x/reset")
    chosen.send_notification("c@d.co", "New inquiry", "body text")
    assert smtp.events.count("tls") == 2 and smtp.events.count("login mailbox") == 2
    assert [m["To"] for m in smtp.sent] == ["a@b.co", "c@d.co"]
    assert "https://x/reset" in smtp.sent[0].get_content()


def test_smtp_mailer_refuses_incomplete_configuration(
    smtp: type[FakeSMTP], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "smtp_password", None)
    for send in (
        lambda: mailer.SMTPMailer().send_action_link("a@b.co", "s", "u"),
        lambda: mailer.SMTPMailer().send_notification("a@b.co", "s", "b"),
    ):
        with pytest.raises(RuntimeError, match="password"):
            send()
    monkeypatch.setattr(settings, "smtp_host", None)
    for send in (
        lambda: mailer.SMTPMailer().send_action_link("a@b.co", "s", "u"),
        lambda: mailer.SMTPMailer().send_notification("a@b.co", "s", "b"),
    ):
        with pytest.raises(RuntimeError, match="configured"):
            send()
    assert smtp.sent == []


def test_mailer_without_smtp(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(settings, "smtp_host", None)
    monkeypatch.setattr(settings, "environment", "development")
    console = mailer.get_mailer()
    console.send_action_link("a@b.co", "Hi", "https://x")
    console.send_notification("a@b.co", "Hi", "note body")
    assert "note body" in capsys.readouterr().out
    monkeypatch.setattr(settings, "environment", "production")
    admin_only = mailer.get_mailer()
    admin_only.send_action_link("a@b.co", "Hi", "https://secret")
    admin_only.send_notification("a@b.co", "Hi", "secret")
    assert admin_only.exposes_action_link and not admin_only.can_deliver_to_user
    assert capsys.readouterr().out == ""  # nothing sensitive printed outside development
