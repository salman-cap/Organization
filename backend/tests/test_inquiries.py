"""BE-7: public lead capture and admin triage."""

from __future__ import annotations

import io
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1 import public_inquiries  # noqa: F401  (ensures the router is imported)
from app.core.config import settings
from app.core.rate_limit import inquiry_burst_limiter
from app.main import app
from app.models import AuditLog, Inquiry, InquiryAttachment, InquiryStatusHistory
from app.services import inquiry_service
from app.services.captcha import get_captcha
from app.services.form_token import form_token_is_plausible
from app.services.mailer import get_mailer
from app.storage.memory import InMemoryStorage
from tests.helpers import csrf_headers, login

ADMIN = ("admin@savexa.com", "TestPass123!")
EDITOR = ("editor@savexa.com", "EditorPass123!")
URL = "/api/v1/public/inquiries"
DESCRIPTION = "We need a new customer portal with invoicing and reporting for our team."


class RecordingMailer:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.fail = False

    def send_action_link(self, recipient: str, subject: str, action_url: str) -> None:
        raise AssertionError("not used")

    def send_notification(self, recipient: str, subject: str, body: str) -> None:
        if self.fail:
            raise RuntimeError("smtp down")
        self.sent.append((recipient, subject, body))


class Captcha:
    def __init__(self) -> None:
        self.ok = True

    def verify(self, token: str | None, ip: str | None) -> bool:
        return self.ok


@pytest.fixture
def mailer() -> Iterator[RecordingMailer]:
    recorder = RecordingMailer()
    app.dependency_overrides[get_mailer] = lambda: recorder
    yield recorder
    app.dependency_overrides.pop(get_mailer, None)


@pytest.fixture
def captcha() -> Iterator[Captcha]:
    fake = Captcha()
    app.dependency_overrides[get_captcha] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_captcha, None)


@pytest.fixture(autouse=True)
def _inquiry_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(settings, "inquiry_min_fill_seconds", 0)
    inquiry_burst_limiter.reset()
    yield
    inquiry_burst_limiter.reset()


def token(client: TestClient) -> str:
    response = client.get(f"{URL}/form-token")
    assert response.status_code == 200
    return str(response.json()["data"]["form_token"])


def payload(client: TestClient, **overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "full_name": "Ada Lovelace",
        "email": "ada@example.com",
        "project_type": "web_application",
        "description": DESCRIPTION,
        "consent": "true",
        "form_token": token(client),
    }
    body.update(overrides)
    return {k: v for k, v in body.items() if v is not None}


def submit(
    client: TestClient,
    files: dict[str, tuple[str, bytes, str]] | None = None,
    **overrides: object,
):
    return client.post(URL, data=payload(client, **overrides), files=files)


def png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(out, format="PNG")
    return out.getvalue()


def admin(client: TestClient, creds: tuple[str, str] = ADMIN) -> TestClient:
    client.cookies.clear()
    assert login(client, *creds).status_code == 200
    return client


def call(client: TestClient, method: str, url: str, **kw: object):
    return client.request(method, f"/api/v1{url}", headers=csrf_headers(client), **kw)


# ----------------------------------------------------------------------- public submit


def test_valid_submission_is_persisted_with_history_and_hashed_ip(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    response = submit(client, phone="+1 555 123 4567", company="Analytical Engines")
    assert response.status_code == 201, response.text
    code = response.json()["data"]["reference_code"]
    assert code.startswith(f"SX-{datetime.now(UTC).year}-")
    with session_factory() as session:
        inquiry = session.scalars(select(Inquiry)).one()
        assert inquiry.reference_code == code
        assert inquiry.status == "new"
        assert inquiry.consent_at is not None
        assert inquiry.company == "Analytical Engines"
        history = session.scalars(select(InquiryStatusHistory)).one()
        assert (history.from_status, history.to_status, history.changed_by) == (None, "new", None)


def test_invalid_payload_returns_field_level_errors(client: TestClient) -> None:
    response = client.post(
        URL,
        data={
            "full_name": "A",
            "email": "nope",
            "project_type": "teleportation",
            "description": "too short",
            "consent": "false",
        },
    )
    assert response.status_code == 422
    fields = {d["field"] for d in response.json()["error"]["details"]}
    assert {"body.full_name", "body.email", "body.project_type", "body.description"} <= fields
    assert "body.consent" in fields


def test_missing_consent_is_rejected(client: TestClient) -> None:
    response = submit(client, consent="false")
    assert response.status_code == 422


@pytest.mark.parametrize(
    "overrides",
    [
        {"website": "http://spam.example"},  # honeypot
        {"form_token": "not-a-token"},
        {"form_token": None},
        {"description": "Buy now http://a.example http://b.example http://c.example please"},
    ],
)
def test_bot_signals_get_one_identical_generic_rejection(
    client: TestClient, session_factory: sessionmaker[Session], overrides: dict[str, object]
) -> None:
    response = submit(client, **overrides)
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "submission_rejected"
    assert error["message"] == inquiry_service.GENERIC_REJECTION
    assert error["details"] is None
    with session_factory() as session:
        assert session.scalars(select(Inquiry)).all() == []


def test_too_fast_and_stale_tokens_are_rejected(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "inquiry_min_fill_seconds", 30)
    assert submit(client).status_code == 400
    monkeypatch.setattr(settings, "inquiry_min_fill_seconds", 0)
    assert form_token_is_plausible(token(client))
    monkeypatch.setattr(settings, "inquiry_form_token_max_age_seconds", 60)
    fresh = token(client)
    real = time.time
    monkeypatch.setattr(
        "app.services.form_token.datetime",
        type(
            "D",
            (),
            {"now": staticmethod(lambda tz=None: datetime.fromtimestamp(real() + 3600, tz))},
        ),
    )
    assert not form_token_is_plausible(fresh)


def test_captcha_failure_is_the_same_generic_rejection(
    client: TestClient, captcha: Captcha
) -> None:
    captcha.ok = False
    response = submit(client)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "submission_rejected"


def test_flood_from_one_ip_gets_429_with_retry_after(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "inquiry_ip_burst_per_minute", 3)
    statuses = [client.get(f"{URL}/form-token").status_code for _ in range(5)]
    assert statuses == [200, 200, 200, 429, 429]
    response = client.get(f"{URL}/form-token")
    assert response.headers["retry-after"] == "60"
    assert response.json()["error"]["code"] == "rate_limited"


def test_database_limits_per_ip_and_per_email(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inquiry_service, "client_ip", lambda request: "203.0.113.9")
    monkeypatch.setattr(settings, "inquiry_ip_limit_per_hour", 2)
    for i in range(2):
        assert (
            submit(
                client, email=f"user{i}@example.com", description=DESCRIPTION + str(i)
            ).status_code
            == 201
        )
    response = submit(client, email="third@example.com", description=DESCRIPTION + "3")
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


def test_email_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "inquiry_email_limit_per_hour", 2)
    for i in range(2):
        assert submit(client, description=DESCRIPTION + str(i)).status_code == 201
    assert submit(client, description=DESCRIPTION + "x").status_code == 429


def test_duplicate_returns_same_reference_without_new_row_or_email(
    client: TestClient,
    session_factory: sessionmaker[Session],
    mailer: RecordingMailer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "inquiry_notification_email", "team@savexa.example")
    first = submit(client)
    second = submit(client, email="ADA@example.com")
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    with session_factory() as session:
        assert len(session.scalars(select(Inquiry)).all()) == 1
    assert len(mailer.sent) == 1


def test_notification_has_no_description_and_failure_does_not_fail_submission(
    client: TestClient, mailer: RecordingMailer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "inquiry_notification_email", "team@savexa.example")
    assert submit(client).status_code == 201
    recipient, subject, body = mailer.sent[0]
    assert recipient == "team@savexa.example"
    assert "Ada Lovelace" in body and "web_application" in body
    assert DESCRIPTION not in body
    mailer.fail = True
    assert submit(client, description=DESCRIPTION + " again").status_code == 201


def test_no_notification_when_unconfigured(client: TestClient, mailer: RecordingMailer) -> None:
    assert submit(client).status_code == 201
    assert mailer.sent == []


# ------------------------------------------------------------------------ attachments


def test_image_attachment_is_stored_privately_and_sniffed(
    client: TestClient, session_factory: sessionmaker[Session], storage: InMemoryStorage
) -> None:
    response = submit(
        client, files={"attachment": ("../../brief.exe", png(), "application/x-msdownload")}
    )
    assert response.status_code == 201, response.text
    with session_factory() as session:
        attachment = session.scalars(select(InquiryAttachment)).one()
        assert attachment.storage_key.startswith("private/inquiries/")
        assert attachment.mime_type == "image/png"
        assert attachment.storage_key.endswith(".png")
        assert attachment.original_name == "brief.exe"
        assert attachment.scan_status == "skipped"
    assert attachment.storage_key in storage.objects
    assert client.get(f"/api/v1/public/media/{attachment.storage_key}").status_code == 404


def test_pdf_is_accepted(client: TestClient, session_factory: sessionmaker[Session]) -> None:
    response = submit(
        client, files={"attachment": ("spec.pdf", b"%PDF-1.7\nbody", "application/pdf")}
    )
    assert response.status_code == 201
    with session_factory() as session:
        assert session.scalars(select(InquiryAttachment)).one().mime_type == "application/pdf"


@pytest.mark.parametrize(
    "name,data",
    [
        ("run.exe", b"MZ\x90\x00 executable"),
        ("logo.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>"),
        ("page.html", b"<html><script>1</script></html>"),
    ],
)
def test_unsupported_attachment_is_415_and_nothing_is_saved(
    client: TestClient,
    session_factory: sessionmaker[Session],
    storage: InMemoryStorage,
    name: str,
    data: bytes,
) -> None:
    response = submit(client, files={"attachment": (name, data, "application/pdf")})
    assert response.status_code == 415
    with session_factory() as session:
        assert session.scalars(select(Inquiry)).all() == []
    assert storage.objects == {}


def test_oversized_attachment_is_413(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "inquiry_max_attachment_bytes", 100)
    response = submit(
        client, files={"attachment": ("a.pdf", b"%PDF-" + b"x" * 500, "application/pdf")}
    )
    assert response.status_code == 413


def test_empty_file_field_is_ignored(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    assert (
        submit(client, files={"attachment": ("", b"", "application/octet-stream")}).status_code
        == 201
    )
    with session_factory() as session:
        assert session.scalars(select(InquiryAttachment)).all() == []


# ----------------------------------------------------------------------------- admin


def seed_inquiry(client: TestClient, n: int = 0, **overrides: object) -> str:
    response = submit(
        client, email=f"person{n}@example.com", description=DESCRIPTION + f" #{n}", **overrides
    )
    assert response.status_code == 201, response.text
    return str(response.json()["data"]["reference_code"])


def first_id(client: TestClient, code: str | None = None) -> str:
    items = call(client, "GET", "/admin/inquiries" + (f"?q={code}" if code else "")).json()["data"]
    return str(items[0]["id"])


def test_anonymous_and_editor_cannot_use_admin_inquiries(client: TestClient) -> None:
    seed_inquiry(client)
    client.cookies.clear()
    assert client.get("/api/v1/admin/inquiries").status_code == 401
    admin(client, EDITOR)
    assert call(client, "GET", "/admin/inquiries").status_code == 403
    admin(client)
    inquiry_id = first_id(client)
    admin(client, EDITOR)
    for method, url, kw in [
        ("GET", f"/admin/inquiries/{inquiry_id}", {}),
        ("PATCH", f"/admin/inquiries/{inquiry_id}", {"json": {"status": "reviewed"}}),
        ("POST", f"/admin/inquiries/{inquiry_id}/notes", {"json": {"body": "x"}}),
    ]:
        assert call(client, method, url, **kw).status_code == 403


def test_list_filters_paginate_and_never_leak_private_fields(client: TestClient) -> None:
    codes = [seed_inquiry(client, n, company="Acme" if n == 0 else None) for n in range(3)]
    admin(client)
    listing = call(client, "GET", "/admin/inquiries?page_size=2").json()
    assert listing["meta"]["total"] == 3 and len(listing["data"]) == 2
    assert call(client, "GET", f"/admin/inquiries?q={codes[1]}").json()["meta"]["total"] == 1
    assert call(client, "GET", "/admin/inquiries?q=acme").json()["meta"]["total"] == 1
    assert call(client, "GET", "/admin/inquiries?status=closed").json()["meta"]["total"] == 0
    assert call(client, "GET", "/admin/inquiries?assignee=unassigned").json()["meta"]["total"] == 3
    future = (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert call(client, "GET", f"/admin/inquiries?from={future}").json()["meta"]["total"] == 0
    assert call(client, "GET", "/admin/inquiries?status=bogus").status_code == 422
    assert "ip_hash" not in listing["data"][0]
    detail = call(client, "GET", f"/admin/inquiries/{listing['data'][0]['id']}").json()["data"]
    assert "ip_hash" not in detail and "user_agent" not in detail


def test_status_change_writes_history_and_audit_but_noop_does_not(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    seed_inquiry(client)
    admin(client)
    inquiry_id = first_id(client)
    response = call(client, "PATCH", f"/admin/inquiries/{inquiry_id}", json={"status": "reviewed"})
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == "reviewed"
    assert [(h["from_status"], h["to_status"]) for h in data["status_history"]] == [
        (None, "new"),
        ("new", "reviewed"),
    ]
    assert data["status_history"][1]["changed_by_name"] == "Test Super Admin"
    call(client, "PATCH", f"/admin/inquiries/{inquiry_id}", json={"status": "reviewed"})
    with session_factory() as session:
        actions = [
            a.action for a in session.scalars(select(AuditLog)) if a.action.startswith("inquiry.")
        ]
        assert actions == ["inquiry.update"]
        assert len(session.scalars(select(InquiryStatusHistory)).all()) == 2
    assert (
        call(
            client, "PATCH", f"/admin/inquiries/{inquiry_id}", json={"status": "bogus"}
        ).status_code
        == 422
    )


def test_assignment_and_unassignment(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    seed_inquiry(client)
    admin(client)
    inquiry_id = first_id(client)
    me = call(client, "GET", "/auth/me").json()["data"]["user"]["id"]
    assigned = call(client, "PATCH", f"/admin/inquiries/{inquiry_id}", json={"assigned_to": me})
    assert assigned.json()["data"]["assigned_to"] == me
    assert call(client, "GET", f"/admin/inquiries?assignee={me}").json()["meta"]["total"] == 1
    cleared = call(client, "PATCH", f"/admin/inquiries/{inquiry_id}", json={"assigned_to": None})
    assert cleared.json()["data"]["assigned_to"] is None
    missing = call(
        client,
        "PATCH",
        f"/admin/inquiries/{inquiry_id}",
        json={"assigned_to": "00000000-0000-0000-0000-000000000001"},
    )
    assert missing.status_code == 422
    with session_factory() as session:
        assert [
            a.action for a in session.scalars(select(AuditLog)) if a.action.startswith("inquiry.")
        ] == [
            "inquiry.update",
            "inquiry.update",
        ]


def test_notes_record_author(client: TestClient) -> None:
    seed_inquiry(client)
    admin(client)
    inquiry_id = first_id(client)
    response = call(
        client, "POST", f"/admin/inquiries/{inquiry_id}/notes", json={"body": "  Called them  "}
    )
    assert response.status_code == 201
    note = response.json()["data"]["notes"][0]
    assert note["body"] == "Called them" and note["author_name"] == "Test Super Admin"
    assert (
        call(
            client, "POST", f"/admin/inquiries/{inquiry_id}/notes", json={"body": "  "}
        ).status_code
        == 422
    )


def test_unknown_inquiry_is_404(client: TestClient) -> None:
    admin(client)
    assert (
        call(client, "GET", "/admin/inquiries/00000000-0000-0000-0000-000000000001").status_code
        == 404
    )


def test_attachment_download_is_authenticated_attachment_disposition_and_audited(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    data = png()
    submit(client, files={"attachment": ("my brief.png", data, "image/png")})
    admin(client)
    inquiry_id = first_id(client)
    detail = call(client, "GET", f"/admin/inquiries/{inquiry_id}").json()["data"]
    assert detail["attachment_count"] == 1
    attachment = detail["attachments"][0]
    assert "storage_key" not in attachment
    response = call(client, "GET", f"/admin/inquiries/{inquiry_id}/attachments/{attachment['id']}")
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(response.content)).size == (40, 30)
    other = call(
        client,
        "GET",
        f"/admin/inquiries/00000000-0000-0000-0000-000000000001/attachments/{attachment['id']}",
    )
    assert other.status_code == 404
    client.cookies.clear()
    assert (
        client.get(
            f"/api/v1/admin/inquiries/{inquiry_id}/attachments/{attachment['id']}"
        ).status_code
        == 401
    )
    with session_factory() as session:
        assert "inquiry.attachment_download" in [
            a.action for a in session.scalars(select(AuditLog))
        ]


def test_infected_attachment_cannot_be_downloaded(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    submit(client, files={"attachment": ("a.png", png(), "image/png")})
    with session_factory() as session:
        row = session.scalars(select(InquiryAttachment)).one()
        row.scan_status = "infected"
        session.commit()
        ids = (str(row.inquiry_id), str(row.id))
    admin(client)
    assert call(client, "GET", f"/admin/inquiries/{ids[0]}/attachments/{ids[1]}").status_code == 403


# ----------------------------------------------------------------------------- purge


def test_purge_is_dry_run_by_default_and_deletes_old_rows_and_files(
    client: TestClient, session_factory: sessionmaker[Session], storage: InMemoryStorage
) -> None:
    submit(client, files={"attachment": ("a.png", png(), "image/png")})
    seed_inquiry(client, 5)
    with session_factory() as session:
        old = session.scalars(select(Inquiry).order_by(Inquiry.created_at)).first()
        assert old is not None
        old.created_at = datetime.now(UTC) - timedelta(days=400)
        session.commit()
        assert inquiry_service.purge_older_than(session, storage, days=365, execute=False) == (1, 1)
        assert len(session.scalars(select(Inquiry)).all()) == 2
        assert inquiry_service.purge_older_than(session, storage, days=365, execute=True) == (1, 1)
        assert len(session.scalars(select(Inquiry)).all()) == 1
        assert session.scalars(select(InquiryAttachment)).all() == []
        assert "inquiry.purge" in [a.action for a in session.scalars(select(AuditLog))]
    assert storage.objects == {}


def test_helpers() -> None:
    assert inquiry_service.hash_ip(None) is None
    assert inquiry_service.hash_ip("1.2.3.4") == inquiry_service.hash_ip("1.2.3.4")
    assert "1.2.3.4" not in str(inquiry_service.hash_ip("1.2.3.4"))
    codes = {inquiry_service.new_reference_code() for _ in range(50)}
    assert len(codes) == 50 and all(len(c) == len("SX-2026-ABCDEF") for c in codes)
