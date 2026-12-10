"""Admin workflow, permissions and validation for services, projects and case studies."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.html_sanitizer import sanitize_html
from app.utils.slug import slugify
from tests.factories import make_category, make_media, make_technology
from tests.helpers import csrf_headers, login

ADMIN = ("admin@savexa.com", "TestPass123!")
EDITOR = ("editor@savexa.com", "EditorPass123!")


def call(client: TestClient, method: str, url: str, **kwargs):
    return client.request(method, f"/api/v1{url}", headers=csrf_headers(client), **kwargs)


def as_user(client: TestClient, creds: tuple[str, str]) -> TestClient:
    client.cookies.clear()
    assert login(client, *creds).status_code == 200
    return client


@pytest.fixture
def category_id(session_factory: sessionmaker[Session]) -> str:
    with session_factory() as session:
        category = make_category(session)
        session.commit()
        return str(category.id)


# --- HTML sanitiser and slugs ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("dirty", "clean"),
    [
        ("<p>Hi <script>alert(1)</script>there</p>", "<p>Hi there</p>"),
        ('<a href="javascript:alert(1)">x</a>', "<a>x</a>"),
        ('<a href=" JaVa\nScRiPt:alert(1)">x</a>', "<a>x</a>"),
        ('<a href="//evil.test">x</a>', "<a>x</a>"),
        ('<img src=x onerror="alert(1)">text', "text"),
        ('<p onclick="x()">ok</p>', "<p>ok</p>"),
        ("<style>body{}</style><b>bold</b>", "<b>bold</b>"),
        ("<p>unclosed <b>bold", "<p>unclosed <b>bold</b></p>"),
        ("a < b & c", "a &lt; b &amp; c"),
        ("<iframe src='x'>inner</iframe>after", "after"),
    ],
)
def test_html_sanitizer_removes_dangerous_markup(dirty: str, clean: str) -> None:
    assert sanitize_html(dirty) == clean


def test_html_sanitizer_keeps_safe_links() -> None:
    out = sanitize_html('<a href="https://example.com/a?b=1&c=2">go</a>')
    assert out == (
        '<a href="https://example.com/a?b=1&amp;c=2" rel="noopener noreferrer nofollow">go</a>'
    )
    assert sanitize_html(None) is None


def test_slugify() -> None:
    assert slugify("  Héllo, Wörld! 2024 ") == "hello-world-2024"
    assert slugify("!!!") == "item"


# --- Services: create, permissions, workflow ------------------------------------------------


def create_service(client: TestClient, **fields: object) -> dict:
    response = call(client, "POST", "/admin/services", json={"name": "Web Apps", **fields})
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_editor_creates_private_draft_with_generated_slug(client: TestClient) -> None:
    as_user(client, EDITOR)
    service = create_service(client)
    assert service["publication_state"] == "draft"
    assert service["visibility"] == "private"
    assert service["slug"] == "web-apps"
    assert create_service(client)["slug"] == "web-apps-2"  # collisions get a suffix


def test_explicit_duplicate_slug_is_409_and_bad_slug_is_422(client: TestClient) -> None:
    as_user(client, ADMIN)
    create_service(client, slug="same")
    taken = call(client, "POST", "/admin/services", json={"name": "B", "slug": "same"})
    assert taken.status_code == 409
    bad = call(client, "POST", "/admin/services", json={"name": "B", "slug": "Not A Slug"})
    assert bad.status_code == 422


def test_editor_cannot_change_visibility_or_set_state(client: TestClient) -> None:
    as_user(client, EDITOR)
    denied = call(client, "POST", "/admin/services", json={"name": "X", "visibility": "public"})
    assert denied.status_code == 403
    # publication_state is not a writable field at all
    forbidden = call(
        client, "POST", "/admin/services", json={"name": "X", "publication_state": "published"}
    )
    assert forbidden.status_code == 422


def test_workflow_roles_and_transitions(client: TestClient) -> None:
    as_user(client, EDITOR)
    service = create_service(client, summary="Ready to go")
    sid = service["id"]

    assert (
        call(client, "POST", f"/admin/services/{sid}/submit").json()["data"]["publication_state"]
        == "in_review"
    )
    assert call(client, "POST", f"/admin/services/{sid}/publish").status_code == 403
    assert call(client, "POST", f"/admin/services/{sid}/submit").status_code == 409  # not a draft

    as_user(client, ADMIN)
    published = call(client, "POST", f"/admin/services/{sid}/publish").json()["data"]
    assert published["publication_state"] == "published"
    assert published["published_at"] is not None
    assert published["published_by"] is not None
    assert call(client, "POST", f"/admin/services/{sid}/publish").status_code == 409

    back = call(client, "POST", f"/admin/services/{sid}/unpublish").json()["data"]
    assert back["publication_state"] == "draft"
    assert (
        call(client, "POST", f"/admin/services/{sid}/archive").json()["data"]["publication_state"]
        == "archived"
    )
    # an archived item can be restored to draft
    assert call(client, "POST", f"/admin/services/{sid}/unpublish").status_code == 200


def test_reject_returns_in_review_to_draft(client: TestClient) -> None:
    as_user(client, EDITOR)
    sid = create_service(client)["id"]
    call(client, "POST", f"/admin/services/{sid}/submit")
    assert call(client, "POST", f"/admin/services/{sid}/reject").status_code == 403
    as_user(client, ADMIN)
    assert (
        call(client, "POST", f"/admin/services/{sid}/reject").json()["data"]["publication_state"]
        == "draft"
    )
    assert call(client, "POST", f"/admin/services/{sid}/reject").status_code == 409


def test_publish_requires_complete_content(client: TestClient) -> None:
    as_user(client, ADMIN)
    sid = create_service(client)["id"]  # no summary
    response = call(client, "POST", f"/admin/services/{sid}/publish")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "publish_incomplete"
    assert response.json()["error"]["details"] == {"missing": ["summary"]}


def test_scheduled_publish_date_is_respected(client: TestClient) -> None:
    as_user(client, ADMIN)
    sid = create_service(client, summary="s", visibility="public")["id"]
    future = "2999-01-01T00:00:00Z"
    call(client, "POST", f"/admin/services/{sid}/publish", json={"published_at": future})
    assert client.get("/api/v1/public/services").json()["data"] == []  # not yet visible


def test_editing_published_content_needs_edit_published(client: TestClient) -> None:
    as_user(client, ADMIN)
    sid = create_service(client, summary="s")["id"]
    call(client, "POST", f"/admin/services/{sid}/publish")
    as_user(client, EDITOR)
    assert call(client, "PATCH", f"/admin/services/{sid}", json={"name": "New"}).status_code == 403
    assert (
        call(client, "PUT", f"/admin/services/{sid}/points", json={"items": []}).status_code == 403
    )
    as_user(client, ADMIN)
    assert call(client, "PATCH", f"/admin/services/{sid}", json={"name": "New"}).status_code == 200


def test_published_content_cannot_be_deleted_until_archived(client: TestClient) -> None:
    as_user(client, ADMIN)
    sid = create_service(client, summary="s")["id"]
    call(client, "POST", f"/admin/services/{sid}/publish")
    assert call(client, "DELETE", f"/admin/services/{sid}").status_code == 409
    call(client, "POST", f"/admin/services/{sid}/archive")
    assert call(client, "DELETE", f"/admin/services/{sid}").status_code == 204
    assert call(client, "GET", f"/admin/services/{sid}").status_code == 404
    as_user(client, EDITOR)
    other = create_service(client)["id"]
    assert call(client, "DELETE", f"/admin/services/{other}").status_code == 403


def test_service_html_is_sanitised_and_children_replace_atomically(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        tech = make_technology(session)
        session.commit()
        tech_id = str(tech.id)
    as_user(client, EDITOR)
    service = create_service(client, description="<p>ok</p><script>alert(1)</script>")
    assert service["description"] == "<p>ok</p>"
    sid = service["id"]

    points = {"items": [{"kind": "included", "body": "A"}, {"kind": "process_step", "body": "B"}]}
    data = call(client, "PUT", f"/admin/services/{sid}/points", json=points).json()["data"]
    assert [p["body"] for p in data["points"]] == ["A", "B"]
    data = call(
        client, "PUT", f"/admin/services/{sid}/points", json={"items": points["items"][1:]}
    ).json()["data"]
    assert [p["body"] for p in data["points"]] == ["B"]
    assert (
        call(
            client,
            "PUT",
            f"/admin/services/{sid}/points",
            json={"items": [{"kind": "x", "body": "y"}]},
        ).status_code
        == 422
    )

    ok = call(
        client, "PUT", f"/admin/services/{sid}/technologies", json={"technology_ids": [tech_id]}
    )
    assert ok.json()["data"]["technologies"][0]["id"] == tech_id
    missing = call(
        client,
        "PUT",
        f"/admin/services/{sid}/technologies",
        json={"technology_ids": [str(uuid4())]},
    )
    assert missing.status_code == 422


def test_reorder_services(client: TestClient) -> None:
    as_user(client, ADMIN)
    a, b = create_service(client, name="A")["id"], create_service(client, name="B")["id"]
    items = [{"id": a, "sort_order": 2}, {"id": b, "sort_order": 1}]
    out = call(client, "PUT", "/admin/services/reorder", json={"items": items}).json()["data"]
    assert [s["name"] for s in out][:2] == ["B", "A"]
    unknown = call(
        client,
        "PUT",
        "/admin/services/reorder",
        json={"items": [{"id": str(uuid4()), "sort_order": 1}]},
    )
    assert unknown.status_code == 422


# --- Projects -------------------------------------------------------------------------------


def create_project(client: TestClient, category_id: str, **fields: object) -> dict:
    body = {"name": "Field Ops", "category_id": category_id, **fields}
    response = call(client, "POST", "/admin/projects", json=body)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_project_validation_rules(client: TestClient, category_id: str) -> None:
    as_user(client, ADMIN)
    project = create_project(client, category_id)
    pid = project["id"]

    dates = call(
        client,
        "PATCH",
        f"/admin/projects/{pid}",
        json={"started_on": "2025-06-01", "completed_on": "2025-01-01"},
    )
    assert dates.status_code == 422
    client_rule = call(
        client, "PATCH", f"/admin/projects/{pid}", json={"client_name": "Acme", "show_client": True}
    )
    assert client_rule.status_code == 422
    ok = call(
        client,
        "PATCH",
        f"/admin/projects/{pid}",
        json={"client_name": "Acme", "client_display_name": "A Client", "show_client": True},
    )
    assert ok.status_code == 200
    assert (
        call(
            client, "PATCH", f"/admin/projects/{pid}", json={"live_url": "javascript:x"}
        ).status_code
        == 422
    )
    bad_cat = call(
        client, "POST", "/admin/projects", json={"name": "X", "category_id": str(uuid4())}
    )
    assert bad_cat.status_code == 422
    assert (
        call(
            client, "PATCH", f"/admin/projects/{pid}", json={"lifecycle_status": "nope"}
        ).status_code
        == 422
    )


def test_project_children_and_media(
    client: TestClient, category_id: str, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        media = make_media(session)
        session.commit()
        media_id = str(media.id)
    as_user(client, EDITOR)
    pid = create_project(client, category_id)["id"]

    media_body = {"items": [{"media_id": media_id, "kind": "screenshot", "caption": "Home"}]}
    data = call(client, "PUT", f"/admin/projects/{pid}/media", json=media_body).json()["data"]
    assert data["media"][0]["media_id"] == media_id
    ghost = {"items": [{"media_id": str(uuid4())}]}
    assert call(client, "PUT", f"/admin/projects/{pid}/media", json=ghost).status_code == 422
    assert (
        call(
            client, "PATCH", f"/admin/projects/{pid}", json={"cover_media_id": str(uuid4())}
        ).status_code
        == 422
    )

    points = {
        "items": [{"kind": "challenge", "body": "Slow"}, {"kind": "solution", "body": "Fast"}]
    }
    data = call(client, "PUT", f"/admin/projects/{pid}/points", json=points).json()["data"]
    assert [p["kind"] for p in data["points"]] == ["challenge", "solution"]


def test_project_listing_filters_and_pagination(client: TestClient, category_id: str) -> None:
    as_user(client, ADMIN)
    for name in ("Alpha", "Beta", "Gamma"):
        create_project(client, category_id, name=name)
    page = call(client, "GET", "/admin/projects?page=1&page_size=2").json()
    assert len(page["data"]) == 2 and page["meta"]["total"] == 3
    assert [p["name"] for p in call(client, "GET", "/admin/projects?q=bet").json()["data"]] == [
        "Beta"
    ]
    assert call(client, "GET", "/admin/projects?state=published").json()["data"] == []
    assert call(client, "GET", "/admin/projects?state=nonsense").status_code == 422


# --- Case studies and verified results ------------------------------------------------------


def create_case_study(client: TestClient, **fields: object) -> dict:
    response = call(client, "POST", "/admin/case-studies", json={"title": "Big win", **fields})
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_case_study_results_must_be_verified_and_reset_on_edit(client: TestClient) -> None:
    as_user(client, ADMIN)
    cid = create_case_study(client, summary="s", visibility="public")["id"]
    result = {"label": "Faster", "value_text": "40%", "evidence_note": "Analytics export, Mar 2025"}
    data = call(
        client, "PUT", f"/admin/case-studies/{cid}/results", json={"items": [result]}
    ).json()["data"]
    rid = data["results"][0]["id"]
    assert data["results"][0]["verified_at"] is None

    verified = call(
        client,
        "POST",
        f"/admin/case-studies/{cid}/results/{rid}/verify",
        json={"client_approved": True},
    ).json()["data"]
    assert verified["results"][0]["verified_at"] is not None
    assert verified["results"][0]["client_approved"] is True

    # an unchanged resubmission keeps the sign-off ...
    same = call(
        client, "PUT", f"/admin/case-studies/{cid}/results", json={"items": [{"id": rid, **result}]}
    ).json()["data"]
    assert same["results"][0]["verified_at"] is not None
    # ... but changing the claim revokes it
    edited = call(
        client,
        "PUT",
        f"/admin/case-studies/{cid}/results",
        json={"items": [{"id": rid, **result, "value_text": "90%"}]},
    ).json()["data"]
    assert edited["results"][0]["verified_at"] is None
    assert edited["results"][0]["client_approved"] is False

    blank = {**result, "evidence_note": ""}
    assert (
        call(
            client, "PUT", f"/admin/case-studies/{cid}/results", json={"items": [blank]}
        ).status_code
        == 422
    )
    unknown = {"items": [{"id": str(uuid4()), **result}]}
    assert (
        call(client, "PUT", f"/admin/case-studies/{cid}/results", json=unknown).status_code == 422
    )


def test_only_verifiers_can_verify_results(client: TestClient) -> None:
    as_user(client, ADMIN)
    cid = create_case_study(client)["id"]
    result = {"label": "L", "value_text": "V", "evidence_note": "E"}
    rid = call(
        client, "PUT", f"/admin/case-studies/{cid}/results", json={"items": [result]}
    ).json()["data"]["results"][0]["id"]
    as_user(client, EDITOR)
    denied = call(client, "POST", f"/admin/case-studies/{cid}/results/{rid}/verify", json={})
    assert denied.status_code == 403


def test_one_case_study_per_project(client: TestClient, category_id: str) -> None:
    as_user(client, ADMIN)
    pid = create_project(client, category_id)["id"]
    create_case_study(client, project_id=pid)
    second = call(client, "POST", "/admin/case-studies", json={"title": "Again", "project_id": pid})
    assert second.status_code == 422
    other = create_case_study(client, title="Other")["id"]
    own = call(
        client, "PUT", f"/admin/case-studies/{other}/related-projects", json={"project_ids": [pid]}
    )
    assert own.status_code == 200
    ghost = call(
        client,
        "PUT",
        f"/admin/case-studies/{other}/related-projects",
        json={"project_ids": [str(uuid4())]},
    )
    assert ghost.status_code == 422


# --- Technologies and categories ------------------------------------------------------------


def test_technology_crud_and_delete_in_use(
    client: TestClient, category_id: str, postgres_engine: object
) -> None:  # FK RESTRICT needs PostgreSQL
    as_user(client, ADMIN)
    created = call(
        client, "POST", "/admin/technologies", json={"name": "Rust", "technology_group": "backend"}
    )
    assert created.status_code == 201
    tid = created.json()["data"]["id"]
    assert created.json()["data"]["slug"] == "rust"
    dupe = call(
        client, "POST", "/admin/technologies", json={"name": "rust", "technology_group": "backend"}
    )
    assert dupe.status_code == 409
    assert (
        call(
            client, "PATCH", f"/admin/technologies/{tid}", json={"is_published": False}
        ).status_code
        == 200
    )

    pid = create_project(client, category_id)["id"]
    call(client, "PUT", f"/admin/projects/{pid}/technologies", json={"technology_ids": [tid]})
    assert call(client, "DELETE", f"/admin/technologies/{tid}").status_code == 409


def test_category_crud_and_delete_in_use(
    client: TestClient, category_id: str, postgres_engine: object
) -> None:  # FK RESTRICT needs PostgreSQL
    as_user(client, ADMIN)
    created = call(client, "POST", "/admin/project-categories", json={"name": "Fintech"})
    assert created.status_code == 201
    cid = created.json()["data"]["id"]
    assert call(client, "DELETE", f"/admin/project-categories/{cid}").status_code == 204
    create_project(client, category_id)
    assert call(client, "DELETE", f"/admin/project-categories/{category_id}").status_code == 409
    as_user(client, EDITOR)
    assert call(client, "POST", "/admin/project-categories", json={"name": "X"}).status_code == 201
    assert call(client, "DELETE", f"/admin/project-categories/{cid}").status_code == 403
