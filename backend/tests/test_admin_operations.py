"""BE-8: dashboard, website settings, audit log."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models import AuditLog, Inquiry, Product, SiteSetting
from app.services import dashboard_service
from tests.factories import make_media, make_project, unique
from tests.helpers import csrf_headers, login

ADMIN = ("admin@savexa.com", "TestPass123!")
EDITOR = ("editor@savexa.com", "EditorPass123!")


def as_user(client: TestClient, creds: tuple[str, str] = ADMIN) -> TestClient:
    client.cookies.clear()
    assert login(client, *creds).status_code == 200
    return client


def call(client: TestClient, method: str, url: str, **kw: Any):
    return client.request(method, f"/api/v1{url}", headers=csrf_headers(client), **kw)


def data(client: TestClient, url: str) -> Any:
    response = call(client, "GET", url)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def add_inquiry(session: Session, status: str, created_at: datetime) -> None:
    session.add(
        Inquiry(
            reference_code=unique("SX"),
            full_name="Someone",
            email="s@example.com",
            project_type="other",
            description="x" * 40,
            status=status,
            consent_at=created_at,
            created_at=created_at,
        )
    )


# ------------------------------------------------------------------------------ dashboard


@pytest.fixture
def fixture_data(session_factory: sessionmaker[Session], client: TestClient) -> None:
    with session_factory() as session:
        for lifecycle in ("completed", "completed", "in_progress", "planned"):
            make_project(session, lifecycle_status=lifecycle)
        for state in ("published", "draft"):
            session.add(
                Product(
                    name=unique("product"),
                    slug=unique("product"),
                    publication_state=state,
                    status="released",
                    published_at=datetime.now(UTC) if state == "published" else None,
                )
            )
        for status, when in [
            ("new", datetime(2026, 1, 15, tzinfo=UTC)),
            ("new", datetime(2026, 3, 1, tzinfo=UTC)),
            ("contacted", datetime(2026, 3, 31, 23, 30, tzinfo=UTC)),
            ("in_discussion", datetime(2026, 4, 2, tzinfo=UTC)),
            ("converted", datetime(2025, 4, 2, tzinfo=UTC)),
        ]:
            add_inquiry(session, status, when)
        session.commit()


def test_summary_and_pipeline_match_the_hand_computed_fixture(
    client: TestClient, fixture_data: None
) -> None:
    as_user(client)
    summary = data(client, "/admin/dashboard/summary")
    assert summary == {
        "total_projects": 4,
        "completed_projects": 2,
        "active_projects": 1,
        "published_products": 1,
        "new_inquiries": 2,
        "pending_inquiries": 2,
    }
    pipeline = {row["status"]: row["count"] for row in data(client, "/admin/dashboard/pipeline")}
    assert pipeline == {
        "new": 2,
        "reviewed": 0,
        "contacted": 1,
        "proposal_sent": 0,
        "in_discussion": 1,
        "converted": 1,
        "closed": 0,
    }


def test_timeseries_is_zero_filled_utc_months(
    session_factory: sessionmaker[Session], fixture_data: None
) -> None:
    with session_factory() as session:
        series = dashboard_service.inquiries_timeseries(
            session, months=4, now=datetime(2026, 4, 20, tzinfo=UTC)
        )
    assert series == [
        {"month": "2026-01", "count": 1},
        {"month": "2026-02", "count": 0},
        {"month": "2026-03", "count": 2},
        {"month": "2026-04", "count": 1},
    ]


def test_timeseries_endpoint(client: TestClient) -> None:
    as_user(client)
    assert len(data(client, "/admin/dashboard/inquiries-timeseries")) == 12
    assert call(client, "GET", "/admin/dashboard/inquiries-timeseries?months=99").status_code == 422


def test_editor_gets_content_numbers_only(client: TestClient, fixture_data: None) -> None:
    as_user(client, EDITOR)
    summary = data(client, "/admin/dashboard/summary")
    assert summary["total_projects"] == 4
    assert summary["new_inquiries"] is None and summary["pending_inquiries"] is None
    for url in (
        "/admin/dashboard/pipeline",
        "/admin/dashboard/inquiries-timeseries",
        "/admin/audit-logs",
        "/admin/audit-logs/export",
        "/admin/settings/company",
    ):
        assert call(client, "GET", url).status_code == 403, url
    assert call(client, "PUT", "/admin/settings/company", json={}).status_code == 403


def test_recent_activity_hides_sensitive_events_from_editor(client: TestClient) -> None:
    as_user(client)
    assert call(client, "POST", "/admin/services", json={"name": "Consulting"}).status_code == 201
    admin_rows = data(client, "/admin/dashboard/recent-activity?limit=50")
    assert {"auth.login", "service.create"} <= {r["action"] for r in admin_rows}
    assert "ip" not in admin_rows[0] and "metadata" not in admin_rows[0]
    as_user(client, EDITOR)
    rows = data(client, "/admin/dashboard/recent-activity?limit=50")
    assert [r["action"] for r in rows] == ["service.create"]
    assert rows[0]["actor_name"] == "Test Super Admin"


# ------------------------------------------------------------------------------- settings


def put(client: TestClient, key: str, body: dict[str, Any]):
    return call(client, "PUT", f"/admin/settings/{key}", json=body)


def test_site_defaults_have_no_invented_content(client: TestClient) -> None:
    response = client.get("/api/v1/public/site")
    assert response.status_code == 200
    site = response.json()["data"]
    assert site["name"] == "Savexa"
    assert site["contact"] == {
        "email": None,
        "phone": None,
        "whatsapp": None,
        "address": None,
        "business_hours": None,
    }
    assert site["social"] == [] and site["navigation"] == []
    etag = response.headers["etag"]
    assert client.get("/api/v1/public/site", headers={"if-none-match": etag}).status_code == 304


def test_settings_changes_appear_on_the_public_site_and_are_audited(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        logo = make_media(session, kind="logo")
        session.commit()
        logo_id = str(logo.id)
    as_user(client)
    assert (
        put(
            client,
            "company",
            {"name": "Savexa Labs", "tagline": "We build", "logo_light_media_id": logo_id},
        ).status_code
        == 200
    )
    assert put(client, "contact", {"email": "team@savexa.com"}).status_code == 200
    assert (
        put(
            client, "social", {"links": [{"platform": "github", "url": "https://github.com/x"}]}
        ).status_code
        == 200
    )
    nav = {
        "items": [
            {"label": "Work", "href": "/projects"},
            {"label": "Hidden", "href": "/x", "visible": False},
        ]
    }
    assert put(client, "navigation", nav).status_code == 200
    assert put(client, "theme", {"primary_color": "#0f172a"}).status_code == 200
    site = client.get("/api/v1/public/site").json()["data"]
    assert site["name"] == "Savexa Labs"
    assert site["logo_light"]["id"] == logo_id
    assert site["contact"]["email"] == "team@savexa.com"
    assert site["social"] == [{"platform": "github", "url": "https://github.com/x"}]
    assert site["navigation"] == [{"label": "Work", "href": "/projects"}]
    assert site["theme"]["primary_color"] == "#0f172a"
    assert data(client, "/admin/settings/company")["value"]["name"] == "Savexa Labs"

    # Media used by a setting cannot be deleted out from under the site.
    assert call(client, "DELETE", f"/admin/media/{logo_id}").status_code == 409

    # Re-saving the same value is not a change.
    assert put(client, "theme", {"primary_color": "#0f172a"}).status_code == 200
    with session_factory() as session:
        entries = session.scalars(
            select(AuditLog).where(AuditLog.action == "settings.update")
        ).all()
        assert sorted(e.metadata_json["key"] for e in entries if e.metadata_json) == [
            "company",
            "contact",
            "navigation",
            "social",
            "theme",
        ]


@pytest.mark.parametrize(
    "key,body",
    [
        ("company", {"name": ""}),
        ("company", {"name": "x", "unknown": 1}),
        ("company", {"logo_light_media_id": "00000000-0000-0000-0000-000000000001"}),
        ("contact", {"email": "nope"}),
        ("social", {"links": [{"platform": "x", "url": "javascript:alert(1)"}]}),
        ("navigation", {"items": [{"label": "a", "href": "javascript:alert(1)"}]}),
        ("navigation", {"items": [{"label": "a", "href": "//evil.example"}]}),
        ("theme", {"primary_color": "red"}),
        ("footer", {"columns": [{"title": "t"}] * 6}),
    ],
)
def test_invalid_settings_are_rejected_and_not_stored(
    client: TestClient, session_factory: sessionmaker[Session], key: str, body: dict[str, Any]
) -> None:
    with session_factory() as session:
        before = session.get(SiteSetting, key)
        original = before.value if before else None
    as_user(client)
    response = put(client, key, body)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["details"]
    with session_factory() as session:
        row = session.get(SiteSetting, key)
        assert (row.value if row else None) == original


def test_unknown_settings_group_is_404(client: TestClient) -> None:
    as_user(client)
    assert call(client, "GET", "/admin/settings/nope").status_code == 404
    assert put(client, "nope", {}).status_code == 404


def test_one_corrupt_group_does_not_break_the_public_site(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        row = session.get(SiteSetting, "theme")
        assert row is not None
        row.value = {"primary_color": "not-a-colour"}
        session.commit()
    response = client.get("/api/v1/public/site")
    assert response.status_code == 200
    assert response.json()["data"]["theme"]["primary_color"] is None


# ------------------------------------------------------------------------------ audit log


def test_audit_log_filters_and_csv_export(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    as_user(client)
    assert put(client, "company", {"name": "Changed"}).status_code == 200
    listing = call(client, "GET", "/admin/audit-logs?action=settings.").json()
    assert listing["meta"]["total"] == 1
    entry = listing["data"][0]
    assert entry["actor"]["email"] == ADMIN[0]
    assert entry["metadata"] == {"key": "company", "changed": ["name"]}
    assert call(client, "GET", "/admin/audit-logs?action=.update").json()["meta"]["total"] == 1
    assert call(client, "GET", "/admin/audit-logs?action=%25.").json()["meta"]["total"] == 0
    assert (
        call(client, "GET", "/admin/audit-logs?entity_type=site_setting").json()["meta"]["total"]
        == 1
    )
    with session_factory() as session:
        session.add(
            AuditLog(action="x.test", entity_type="x", user_agent="=HYPERLINK(1)", ip="10.0.0.1")
        )
        session.commit()

    response = call(client, "GET", "/admin/audit-logs/export?action=x.")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"].startswith("attachment")
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert len(rows) == 1
    assert rows[0]["user_agent"] == "'=HYPERLINK(1)"
    with session_factory() as session:
        assert session.scalars(select(AuditLog).where(AuditLog.action == "audit.export")).one()


def test_audit_log_has_no_write_routes(client: TestClient) -> None:
    as_user(client)
    assert call(client, "POST", "/admin/audit-logs", json={}).status_code == 405
    assert call(client, "DELETE", "/admin/audit-logs").status_code == 405
    assert client.cookies  # still signed in
    client.cookies.clear()
    assert client.get("/api/v1/admin/audit-logs").status_code == 401
