"""Admin APIs for products, updates, blog, testimonials, team and milestones."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from tests.factories import make_category, make_media, make_project, make_technology
from tests.helpers import csrf_headers, login

ADMIN = ("admin@savexa.com", "TestPass123!")
EDITOR = ("editor@savexa.com", "EditorPass123!")


def call(client: TestClient, method: str, url: str, **kwargs):
    return client.request(method, f"/api/v1{url}", headers=csrf_headers(client), **kwargs)


def as_user(client: TestClient, creds: tuple[str, str]) -> TestClient:
    client.cookies.clear()
    assert login(client, *creds).status_code == 200
    return client


def post(client: TestClient, url: str, body: dict) -> dict:
    response = call(client, "POST", url, json=body)
    assert response.status_code == 201, response.text
    return response.json()["data"]


# --- Products -------------------------------------------------------------------------------


def test_product_workflow_children_and_validation(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        tech, media = make_technology(session), make_media(session)
        session.commit()
        tech_id, media_id = str(tech.id), str(media.id)
    as_user(client, EDITOR)
    product = post(client, "/admin/products", {"name": "Fieldly"})
    pid = product["id"]
    assert (product["publication_state"], product["visibility"], product["status"]) == (
        "draft",
        "private",
        "in_development",
    )
    assert (
        call(client, "POST", "/admin/products", json={"name": "X", "status": "vapour"}).status_code
        == 422
    )
    assert (
        call(client, "PATCH", f"/admin/products/{pid}", json={"website_url": "ftp://x"}).status_code
        == 422
    )

    features = {"items": [{"title": "Offline mode", "description": "Works anywhere"}]}
    data = call(client, "PUT", f"/admin/products/{pid}/features", json=features).json()["data"]
    assert data["features"][0]["title"] == "Offline mode"
    call(client, "PUT", f"/admin/products/{pid}/technologies", json={"technology_ids": [tech_id]})
    data = call(
        client, "PUT", f"/admin/products/{pid}/media", json={"items": [{"media_id": media_id}]}
    ).json()["data"]
    assert data["media"][0]["media_id"] == media_id
    assert (
        call(
            client,
            "PUT",
            f"/admin/products/{pid}/media",
            json={"items": [{"media_id": str(uuid4())}]},
        ).status_code
        == 422
    )

    call(client, "POST", f"/admin/products/{pid}/submit")
    as_user(client, ADMIN)
    incomplete = call(client, "POST", f"/admin/products/{pid}/publish")
    assert incomplete.json()["error"]["details"] == {"missing": ["tagline"]}
    call(client, "PATCH", f"/admin/products/{pid}", json={"tagline": "Field service, simplified"})
    assert call(client, "POST", f"/admin/products/{pid}/publish").status_code == 200


# --- Milestones -----------------------------------------------------------------------------


def test_milestones_replace_and_permissions(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        project = make_project(session, category_id=make_category(session).id)
        session.commit()
        pid = str(project.id)
    as_user(client, EDITOR)
    body = {
        "items": [
            {"title": "Design", "state": "completed"},
            {"title": "Beta", "state": "next", "is_public": False},
        ]
    }
    data = call(client, "PUT", f"/admin/projects/{pid}/milestones", json=body).json()["data"]
    assert [m["title"] for m in data] == ["Design", "Beta"]
    assert data[1]["is_public"] is False
    replaced = call(
        client, "PUT", f"/admin/projects/{pid}/milestones", json={"items": [{"title": "Only"}]}
    ).json()["data"]
    assert [m["title"] for m in replaced] == ["Only"]
    assert (
        call(client, "GET", f"/admin/projects/{pid}/milestones").json()["data"][0]["title"]
        == "Only"
    )
    bad = call(
        client,
        "PUT",
        f"/admin/projects/{pid}/milestones",
        json={"items": [{"title": "x", "state": "?"}]},
    )
    assert bad.status_code == 422
    assert call(client, "GET", f"/admin/projects/{uuid4()}/milestones").status_code == 404


# --- Updates and the disclosure guard -------------------------------------------------------


def make_update(client: TestClient, **fields: object) -> dict:
    return post(
        client,
        "/admin/updates",
        {
            "title": "Shipped",
            "category": "project_update",
            "description": "We shipped it",
            **fields,
        },
    )


def test_public_update_cannot_link_to_non_public_project(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        project = make_project(session, category_id=make_category(session).id)  # private draft
        session.commit()
        pid = str(project.id)
    as_user(client, ADMIN)
    update = make_update(client, project_id=pid, visibility="public")
    uid = update["id"]

    blocked = call(client, "POST", f"/admin/updates/{uid}/publish")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"] == {"field": "project_id"}

    # a private update may link to anything: it reveals nothing
    private = make_update(client, project_id=pid, title="Internal note")
    assert call(client, "POST", f"/admin/updates/{private['id']}/publish").status_code == 200

    # make the project public, publish, then the guard also protects later edits
    call(
        client,
        "PATCH",
        f"/admin/projects/{pid}",
        json={"short_description": "s", "visibility": "public"},
    )
    assert call(client, "POST", f"/admin/projects/{pid}/publish").status_code == 200
    assert call(client, "POST", f"/admin/updates/{uid}/publish").status_code == 200
    other = make_update(client, title="Other")["id"]
    call(client, "PATCH", f"/admin/updates/{other}", json={"visibility": "public"})
    call(client, "POST", f"/admin/updates/{other}/publish")
    private_project = make_project_private(client, session_factory)
    patch = call(client, "PATCH", f"/admin/updates/{other}", json={"project_id": private_project})
    assert patch.status_code == 409


def make_project_private(client: TestClient, session_factory: sessionmaker[Session]) -> str:
    with session_factory() as session:
        project = make_project(session, category_id=make_category(session).id)
        session.commit()
        return str(project.id)


def test_update_validation(client: TestClient) -> None:
    as_user(client, ADMIN)
    assert (
        call(
            client, "POST", "/admin/updates", json={"title": "x", "category": "gossip"}
        ).status_code
        == 422
    )
    ghost = call(
        client,
        "POST",
        "/admin/updates",
        json={"title": "x", "category": "milestone", "project_id": str(uuid4())},
    )
    assert ghost.status_code == 422
    assert call(client, "GET", "/admin/updates?category=milestone").json()["data"] == []


# --- Blog -----------------------------------------------------------------------------------


def test_blog_author_reading_time_and_tags(client: TestClient) -> None:
    as_user(client, EDITOR)
    body = "<p>" + "word " * 450 + "</p>"
    created = post(client, "/admin/blog/posts", {"title": "Long read", "body": body})
    assert created["reading_minutes"] == 3  # 450 words at 200 wpm, rounded up
    assert created["author_id"] is not None
    pid = created["id"]

    short = call(client, "PATCH", f"/admin/blog/posts/{pid}", json={"body": "<p>tiny</p>"}).json()[
        "data"
    ]
    assert short["reading_minutes"] == 1
    fixed = call(
        client, "PATCH", f"/admin/blog/posts/{pid}", json={"body": "<p>x</p>", "reading_minutes": 9}
    ).json()["data"]
    assert fixed["reading_minutes"] == 9  # an explicit value wins

    other_author = call(
        client, "PATCH", f"/admin/blog/posts/{pid}", json={"author_id": str(uuid4())}
    )
    assert other_author.status_code == 403  # editors cannot attribute posts to others

    as_user(client, ADMIN)
    assert (
        call(
            client, "PATCH", f"/admin/blog/posts/{pid}", json={"author_id": str(uuid4())}
        ).status_code
        == 422
    )

    tag = post(client, "/admin/tags", {"name": "Engineering"})
    category = post(client, "/admin/blog/categories", {"name": "Guides"})
    assert tag["slug"] == "engineering"
    data = call(
        client, "PUT", f"/admin/blog/posts/{pid}/tags", json={"tag_ids": [tag["id"]]}
    ).json()["data"]
    assert [t["slug"] for t in data["tags"]] == ["engineering"]
    assert (
        call(
            client, "PUT", f"/admin/blog/posts/{pid}/tags", json={"tag_ids": [str(uuid4())]}
        ).status_code
        == 422
    )
    patched = call(
        client, "PATCH", f"/admin/blog/posts/{pid}", json={"category_id": category["id"]}
    )
    assert patched.json()["data"]["category_id"] == category["id"]
    assert (
        call(
            client, "PATCH", f"/admin/blog/posts/{pid}", json={"category_id": str(uuid4())}
        ).status_code
        == 422
    )

    # sanitised body
    dirty = call(
        client, "PATCH", f"/admin/blog/posts/{pid}", json={"body": "<p>a</p><script>x</script>"}
    )
    assert dirty.json()["data"]["body"] == "<p>a</p>"


def test_blog_taxonomy_crud(client: TestClient) -> None:
    as_user(client, ADMIN)
    category = post(client, "/admin/blog/categories", {"name": "News"})
    assert call(client, "POST", "/admin/blog/categories", json={"name": "news"}).status_code == 409
    renamed = call(
        client, "PATCH", f"/admin/blog/categories/{category['id']}", json={"name": "Press"}
    )
    assert renamed.json()["data"]["name"] == "Press"
    assert call(client, "DELETE", f"/admin/blog/categories/{category['id']}").status_code == 204
    assert call(client, "GET", f"/admin/blog/categories/{category['id']}").status_code == 404
    tag = post(client, "/admin/tags", {"name": "AI"})
    assert call(client, "DELETE", f"/admin/tags/{tag['id']}").status_code == 204


def test_blog_publish_needs_excerpt_and_body(client: TestClient) -> None:
    as_user(client, ADMIN)
    pid = post(client, "/admin/blog/posts", {"title": "Thin"})["id"]
    response = call(client, "POST", f"/admin/blog/posts/{pid}/publish")
    assert response.json()["error"]["details"] == {"missing": ["excerpt", "body"]}


# --- Testimonials ---------------------------------------------------------------------------


def make_testimonial(client: TestClient, **fields: object) -> dict:
    return post(
        client, "/admin/testimonials", {"author_name": "Ada", "quote": "Great work", **fields}
    )


def test_testimonial_requires_consent_before_publish_and_resets_on_edit(client: TestClient) -> None:
    as_user(client, ADMIN)
    tid = make_testimonial(client)["id"]
    assert (
        call(client, "POST", f"/admin/testimonials/{tid}/publish").status_code == 409
    )  # unapproved

    assert (
        call(
            client, "POST", f"/admin/testimonials/{tid}/approve", json={"consent_note": ""}
        ).status_code
        == 422
    )
    assert call(client, "POST", f"/admin/testimonials/{tid}/approve", json={}).status_code == 422
    approved = call(
        client,
        "POST",
        f"/admin/testimonials/{tid}/approve",
        json={"consent_note": "Email from Ada, 2025-03-02"},
    ).json()["data"]
    assert approved["is_approved"] is True
    assert approved["approved_at"] is not None
    assert call(client, "POST", f"/admin/testimonials/{tid}/publish").status_code == 200

    # changing the words voids the consent that covered the old words
    edited = call(
        client, "PATCH", f"/admin/testimonials/{tid}", json={"quote": "Even better"}
    ).json()["data"]
    assert edited["is_approved"] is False
    assert edited["approved_at"] is None
    same = call(client, "POST", f"/admin/testimonials/{tid}/approve", json={"consent_note": "ok"})
    assert same.status_code == 200
    unchanged = call(client, "PATCH", f"/admin/testimonials/{tid}", json={"quote": "Even better"})
    assert unchanged.json()["data"]["is_approved"] is True  # same text keeps approval
    assert (
        call(client, "POST", f"/admin/testimonials/{tid}/unapprove").json()["data"]["is_approved"]
        is False
    )


def test_editor_can_draft_but_not_approve_testimonials(client: TestClient) -> None:
    as_user(client, EDITOR)
    tid = make_testimonial(client)["id"]
    assert (
        call(
            client, "POST", f"/admin/testimonials/{tid}/approve", json={"consent_note": "x"}
        ).status_code
        == 403
    )
    assert call(client, "POST", f"/admin/testimonials/{tid}/submit").status_code == 200
    assert call(client, "POST", f"/admin/testimonials/{tid}/publish").status_code == 403
    assert (
        call(client, "POST", f"/admin/testimonials/{tid}/preview-token").status_code == 404
    )  # no such route


# --- Team -----------------------------------------------------------------------------------


def test_team_crud_and_permissions(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        media = make_media(session)
        session.commit()
        media_id = str(media.id)
    as_user(client, ADMIN)
    member = post(
        client, "/admin/team", {"name": "Grace", "role_title": "CTO", "photo_media_id": media_id}
    )
    assert member["is_published"] is False  # safe default
    assert (
        call(
            client,
            "POST",
            "/admin/team",
            json={"name": "X", "role_title": "Y", "photo_media_id": str(uuid4())},
        ).status_code
        == 422
    )
    call(client, "PATCH", f"/admin/team/{member['id']}", json={"is_published": True})
    assert call(client, "GET", f"/admin/team/{member['id']}").json()["data"]["is_published"] is True
    as_user(client, EDITOR)
    assert call(client, "GET", "/admin/team").status_code == 200
    assert (
        call(client, "POST", "/admin/team", json={"name": "X", "role_title": "Y"}).status_code
        == 403
    )
    as_user(client, ADMIN)
    assert call(client, "DELETE", f"/admin/team/{member['id']}").status_code == 204
