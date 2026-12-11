"""Public catalogue: exposure rule, leak canary, filtering, caching and previews."""

from __future__ import annotations

import itertools
import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from app.api.route_inspection import iter_api_routes
from app.core.config import settings
from app.main import app
from app.models import CaseStudyResult
from tests.factories import (
    add,
    make_case_study,
    make_category,
    make_media,
    make_project,
    make_service,
    make_technology,
)
from tests.helpers import csrf_headers, login

DEBUG = False
CANARY = "CANARY-LEAK"
PAST = datetime(2025, 1, 1, tzinfo=UTC)
STATES = ("draft", "in_review", "published", "archived")
VISIBILITIES = ("public", "private")


def live(**kw: object) -> dict[str, object]:
    return {"publication_state": "published", "visibility": "public", "published_at": PAST, **kw}


def exposure(state: str, visibility: str) -> dict[str, object]:
    return {"publication_state": state, "visibility": visibility, "published_at": PAST}


def get(client: TestClient, url: str, **kw: object):
    return client.get(f"/api/v1/public{url}", **kw)


@pytest.fixture
def db(session_factory: sessionmaker[Session]):
    with session_factory() as session:
        yield session
        session.commit()


# --- The single exposure rule: leak canary ------------------------------------------------


@pytest.fixture
def canary_data(db: Session) -> dict[str, list[str]]:
    category = make_category(db, name="Visible Category")
    visible: dict[str, list[str]] = {"projects": [], "services": [], "case_studies": []}
    hidden: dict[str, list[str]] = {"projects": [], "services": [], "case_studies": []}

    for state, vis in itertools.product(STATES, VISIBILITIES):
        is_live = (state, vis) == ("published", "public")
        label = "Visible" if is_live else f"{CANARY}-{state}-{vis}"
        project = make_project(
            db,
            name=f"{label} project",
            short_description=f"{label} blurb",
            description=f"<p>{label}</p>",
            category_id=category.id,
            client_name=f"{CANARY}-client-{state}-{vis}",
            **exposure(state, vis),
        )
        service = make_service(db, name=f"{label} service", summary=label, **exposure(state, vis))
        study = make_case_study(
            db,
            title=f"{label} study",
            summary=label,
            project_id=project.id,
            **exposure(state, vis),
        )
        bucket = visible if is_live else hidden
        bucket["projects"].append(project.slug)
        bucket["services"].append(service.slug)
        bucket["case_studies"].append(study.slug)
        add(
            db,
            CaseStudyResult(
                case_study_id=study.id,
                label=f"{CANARY}-unverified",
                value_text="1",
                evidence_note=f"{CANARY}-evidence",
            ),
        )
        add(
            db,
            CaseStudyResult(
                case_study_id=study.id,
                label=f"{CANARY}-not-approved",
                value_text="2",
                evidence_note=f"{CANARY}-evidence",
                verified_at=PAST,
            ),
        )
        if is_live:
            add(
                db,
                CaseStudyResult(
                    case_study_id=study.id,
                    label="Approved result",
                    value_text="3",
                    evidence_note=f"{CANARY}-evidence",
                    verified_at=PAST,
                    client_approved=True,
                ),
            )

    future = datetime.now(UTC) + timedelta(days=30)
    for maker, key, kw in (
        (make_project, "projects", {"category_id": category.id, "name": f"{CANARY}-future"}),
        (make_service, "services", {"name": f"{CANARY}-future"}),
        (make_case_study, "case_studies", {"title": f"{CANARY}-future"}),
    ):
        item = maker(db, **kw, **live(published_at=future))
        hidden[key].append(item.slug)
    db.commit()
    return {
        **{f"visible_{k}": v for k, v in visible.items()},
        **{f"hidden_{k}": v for k, v in hidden.items()},
    }


# Every anonymous content route; a new /public route must be added here (or exempted below)
# so it is covered by the canary test.
COVERED = {
    "/api/v1/public/services",
    "/api/v1/public/services/{slug}",
    "/api/v1/public/projects",
    "/api/v1/public/projects/{slug}",
    "/api/v1/public/project-categories",
    "/api/v1/public/case-studies",
    "/api/v1/public/case-studies/{slug}",
    "/api/v1/public/technologies",
}
EXEMPT = {
    "/api/v1/public/site",  # settings only, public by definition (test_admin_operations.py)
    "/api/v1/public/health",
    "/api/v1/public/media/{key:path}",  # content-addressed files, not catalogue rows
    "/api/v1/public/preview/{token}",  # signed token; covered by the preview tests
    # Write-only lead capture; no stored content is ever read back (tests/test_inquiries.py).
    "/api/v1/public/inquiries",
    "/api/v1/public/inquiries/form-token",
}


def test_every_public_route_is_covered_by_the_canary_test() -> None:
    from tests.test_public_catalog import CATALOG_PUBLIC_PATHS

    public = {r.path for r in iter_api_routes(app) if r.path.startswith("/api/v1/public")}
    uncovered = public - COVERED - CATALOG_PUBLIC_PATHS - EXEMPT
    assert uncovered == set(), "Add the new public route to the canary test."


def test_leak_canary_across_all_states_and_visibilities(
    client: TestClient, canary_data: dict[str, list[str]]
) -> None:
    bodies: list[str] = []
    for url in (
        "/services",
        "/projects?page_size=50",
        "/project-categories",
        "/case-studies",
        "/technologies",
    ):
        response = get(client, url)
        assert response.status_code == 200, url
        bodies.append(response.text)
    for resource, key in (
        ("services", "services"),
        ("projects", "projects"),
        ("case-studies", "case_studies"),
    ):
        for slug in canary_data[f"visible_{key}"]:
            response = get(client, f"/{resource}/{slug}")
            assert response.status_code == 200, (resource, slug)
            bodies.append(response.text)
        for slug in canary_data[f"hidden_{key}"]:
            response = get(client, f"/{resource}/{slug}")
            assert response.status_code == 404, (resource, slug)
            bodies.append(response.text)

    everything = "\n".join(bodies)
    assert CANARY not in everything
    assert "client_name" not in everything
    assert "evidence_note" not in everything
    assert "Approved result" in everything  # the verified+approved result is the one shown


def test_lists_contain_exactly_the_live_items(
    client: TestClient, canary_data: dict[str, list[str]]
) -> None:
    projects = get(client, "/projects?page_size=50").json()
    assert [p["slug"] for p in projects["data"]] == canary_data["visible_projects"]
    assert projects["meta"]["total"] == 1
    assert [s["slug"] for s in get(client, "/services").json()["data"]] == canary_data[
        "visible_services"
    ]
    assert [c["slug"] for c in get(client, "/case-studies").json()["data"]] == canary_data[
        "visible_case_studies"
    ]


def test_public_case_study_only_shows_public_projects(client: TestClient, db: Session) -> None:
    category = make_category(db)
    private_project = make_project(
        db, category_id=category.id, name="Hidden", **exposure("published", "private")
    )
    public_project = make_project(db, category_id=category.id, name="Shown", **live())
    study = make_case_study(db, title="Study", summary="s", project_id=private_project.id, **live())
    from app.models import CaseStudyRelatedProject

    add(db, CaseStudyRelatedProject(case_study_id=study.id, project_id=private_project.id))
    add(db, CaseStudyRelatedProject(case_study_id=study.id, project_id=public_project.id))
    db.commit()

    body = get(client, f"/case-studies/{study.slug}").json()["data"]
    assert body["project"] is None
    assert [p["name"] for p in body["related_projects"]] == ["Shown"]
    assert "Hidden" not in json.dumps(get(client, "/case-studies").json())

    # the reverse link: a public project whose case study is private shows no case study
    private_study = make_case_study(
        db, title="Quiet", project_id=public_project.id, **exposure("draft", "private")
    )
    db.commit()
    assert get(client, f"/projects/{public_project.slug}").json()["data"]["case_study"] is None
    assert private_study.slug not in get(client, f"/projects/{public_project.slug}").text


def test_client_name_only_shown_with_consent_and_display_name(
    client: TestClient, db: Session
) -> None:
    category = make_category(db)
    hidden = make_project(
        db,
        category_id=category.id,
        client_name="Secret Corp",
        client_display_name="Friendly",
        **live(),
    )
    shown = make_project(
        db,
        category_id=category.id,
        client_name="Secret Corp 2",
        client_display_name="Friendly Co",
        show_client=True,
        **live(),
    )
    db.commit()
    assert get(client, f"/projects/{hidden.slug}").json()["data"]["client"] is None
    assert get(client, f"/projects/{shown.slug}").json()["data"]["client"] == "Friendly Co"
    assert "Secret Corp" not in get(client, "/projects?page_size=50").text


# --- Independence of lifecycle status and visibility ---------------------------------------


def test_lifecycle_status_and_visibility_are_independent(client: TestClient, db: Session) -> None:
    category = make_category(db)
    combos = {
        "completed-private": ("completed", "private"),
        "completed-public": ("completed", "public"),
        "building-public": ("in_progress", "public"),
        "building-private": ("in_progress", "private"),
    }
    for name, (lifecycle, vis) in combos.items():
        make_project(
            db,
            name=name,
            category_id=category.id,
            lifecycle_status=lifecycle,
            **exposure("published", vis),
        )
    db.commit()
    names = lambda url: sorted(p["name"] for p in get(client, url).json()["data"])  # noqa: E731
    assert names("/projects") == ["building-public", "completed-public"]
    assert names("/projects?status=in_progress") == ["building-public"]
    assert names("/projects?status=completed") == ["completed-public"]
    assert get(client, "/projects?status=bogus").status_code == 422


# --- Filters, sorting, pagination, caching -------------------------------------------------


@pytest.fixture
def catalogue(db: Session) -> dict[str, object]:
    web, mobile = (
        make_category(db, name="Web", slug="web"),
        make_category(db, name="Mobile", slug="mobile"),
    )
    react = make_technology(db, name="ReactX", slug="reactx")
    hidden_tech = make_technology(db, name="Internal", slug="internal", is_published=False)
    for index, (name, category) in enumerate(
        [("Charlie", web), ("Alpha", web), ("Bravo", mobile), ("Delta", web), ("Echo", mobile)]
    ):
        project = make_project(
            db,
            name=name,
            category_id=category.id,
            short_description=f"{name} summary",
            **live(published_at=PAST + timedelta(days=index)),
        )
        if name in ("Alpha", "Bravo"):
            project.technologies = [react, hidden_tech]
    make_project(db, name="Draft", category_id=web.id)
    db.commit()
    return {}


def test_filters_by_category_and_technology(client: TestClient, catalogue: object) -> None:
    def names(query: str) -> list[str]:
        return sorted(p["name"] for p in get(client, f"/projects?{query}").json()["data"])

    assert names("category=web") == ["Alpha", "Charlie", "Delta"]
    assert names("category=mobile") == ["Bravo", "Echo"]
    assert names("technology=reactx") == ["Alpha", "Bravo"]
    assert names("technology=reactx&category=web") == ["Alpha"]
    assert names("technology=internal") == []  # unpublished technologies are not filterable
    assert names("category=nope") == []
    alpha = next(p for p in get(client, "/projects").json()["data"] if p["name"] == "Alpha")
    assert [t["slug"] for t in alpha["technologies"]] == ["reactx"]  # hidden tech not listed


def test_sorting_and_pagination(client: TestClient, catalogue: object) -> None:
    def names(query: str) -> list[str]:
        return [p["name"] for p in get(client, f"/projects?{query}").json()["data"]]

    assert names("sort=name") == ["Alpha", "Bravo", "Charlie", "Delta", "Echo"]
    assert names("sort=-name") == ["Echo", "Delta", "Charlie", "Bravo", "Alpha"]
    assert names("")[0] == "Echo"  # default: newest first
    assert names("sort=published_at")[0] == "Charlie"

    page = get(client, "/projects?sort=name&page=2&page_size=2").json()
    assert [p["name"] for p in page["data"]] == ["Charlie", "Delta"]
    assert page["meta"] == {"page": 2, "page_size": 2, "total": 5, "total_pages": 3}
    assert get(client, "/projects?page=99&page_size=2").json()["data"] == []
    assert get(client, "/projects?page_size=51").status_code == 422
    assert get(client, "/projects?page=0").status_code == 422
    assert get(client, "/projects?sort=client_name").status_code == 422


def test_search_handles_hostile_input(client: TestClient, catalogue: object) -> None:
    for q in ("'", '"', "a & b | !", "%", "_", "\\", "alpha OR", "x" * 100):
        assert get(client, "/projects", params={"q": q}).status_code == 200, q
    assert get(client, "/projects", params={"q": "x" * 101}).status_code == 422
    assert [p["name"] for p in get(client, "/projects?q=alpha").json()["data"]] == ["Alpha"]


def test_full_text_search_ranks_name_above_body(
    client: TestClient, db: Session, postgres_engine
) -> None:
    category = make_category(db)
    make_project(
        db,
        name="Quarterly report",
        category_id=category.id,
        description="<p>mentions blockchain once</p>",
        **live(),
    )
    make_project(
        db, name="Blockchain ledger", category_id=category.id, description="<p>x</p>", **live()
    )
    make_project(db, name="Unrelated", category_id=category.id, description="<p>y</p>", **live())
    db.commit()
    names = [p["name"] for p in get(client, "/projects?q=blockchain").json()["data"]]
    assert names == ["Blockchain ledger", "Quarterly report"]  # weighted: title beats body
    html_only = get(client, "/projects?q=strong").json()["data"]
    assert html_only == []  # markup tags are not searchable text


def test_project_categories_count_only_public_projects(
    client: TestClient, catalogue: object
) -> None:
    data = {
        c["slug"]: c["project_count"] for c in get(client, "/project-categories").json()["data"]
    }
    assert data == {"web": 3, "mobile": 2}  # the draft is not counted


def test_technologies_are_grouped_ordered_and_skip_unpublished(
    client: TestClient, db: Session
) -> None:
    make_technology(db, name="Django", slug="django-x", technology_group="backend")
    make_technology(
        db, name="Hidden", slug="hidden", technology_group="backend", is_published=False
    )
    db.commit()
    groups = get(client, "/technologies").json()["data"]
    order = ["frontend", "backend", "mobile", "database", "devops", "cloud", "ai"]
    assert [g["group"] for g in groups] == [g for g in order if g in {x["group"] for x in groups}]
    assert all(g["technologies"] for g in groups)  # empty groups are omitted
    names = {t["name"] for g in groups for t in g["technologies"]}
    assert "Django" in names and "Hidden" not in names


def test_etag_and_cache_headers(client: TestClient, catalogue: object) -> None:
    first = get(client, "/projects")
    assert first.headers["cache-control"] == "public, max-age=60, stale-while-revalidate=300"
    etag = first.headers["etag"]
    again = get(client, "/projects", headers={"If-None-Match": etag})
    assert again.status_code == 304
    assert again.content == b""
    assert get(client, "/projects?sort=name", headers={"If-None-Match": etag}).status_code == 200


def test_list_endpoints_do_not_issue_per_item_queries(
    client: TestClient, db: Session, session_factory: sessionmaker[Session]
) -> None:
    category = make_category(db)
    techs = [make_technology(db) for _ in range(3)]
    media = make_media(db)

    def add_projects(count: int) -> None:
        for _ in range(count):
            project = make_project(
                db,
                category_id=category.id,
                cover_media_id=media.id,
                thumbnail_media_id=media.id,
                **live(),
            )
            project.technologies = techs
        db.commit()

    counter = {"n": 0}
    bind = session_factory.kw["bind"]

    def count(*_args: object) -> None:
        counter["n"] += 1
        if DEBUG:
            print("SQL>", str(_args[2])[:140].replace("\n", " "))

    def measure(url: str) -> int:
        counter["n"] = 0
        event.listen(bind, "before_cursor_execute", count)
        try:
            assert get(client, url).status_code == 200
        finally:
            event.remove(bind, "before_cursor_execute", count)
        return counter["n"]

    add_projects(2)
    small = measure("/projects?page_size=50")
    add_projects(10)
    large = measure("/projects?page_size=50")
    assert small == large, f"query count grew with result size: {small} -> {large}"

    study_category = make_case_study(db, title="s", summary="s", **live())
    db.commit()
    assert study_category.slug
    small_cs = measure("/case-studies")
    for _ in range(8):
        make_case_study(db, title="x", summary="x", **live())
    db.commit()
    assert measure("/case-studies") == small_cs


# --- Preview tokens -----------------------------------------------------------------------


def test_preview_shows_draft_in_public_shape_without_caching(
    client: TestClient, db: Session
) -> None:
    login(client, "editor@savexa.com", "EditorPass123!")
    category = make_category(db)
    draft = make_project(
        db,
        name="Secret draft",
        category_id=category.id,
        short_description="not public yet",
        client_name=f"{CANARY}-client",
    )
    db.commit()
    assert get(client, f"/projects/{draft.slug}").status_code == 404

    token = client.post(
        f"/api/v1/admin/projects/{draft.id}/preview-token", headers=csrf_headers(client)
    ).json()["data"]["token"]
    client.cookies.clear()  # the preview link works for anyone holding the token
    response = get(client, f"/preview/{token}")
    assert response.status_code == 200
    assert response.json()["data"]["name"] == "Secret draft"
    assert response.headers["cache-control"] == "no-store"
    assert "noindex" in response.headers["x-robots-tag"]
    assert CANARY not in response.text  # still the public shape: no internal fields


def test_invalid_or_expired_preview_tokens_are_indistinguishable_404s(
    client: TestClient, db: Session
) -> None:
    category = make_category(db)
    project = make_project(db, category_id=category.id)
    db.commit()
    secret = settings.jwt_secret_key.get_secret_value()
    wrong_key_token = jwt.encode({"token_type": "preview"}, "x" * 40, "HS256")

    def token(**override: object) -> str:
        now = datetime.now(UTC)
        claims = {
            "token_type": "preview",
            "res": "projects",
            "sub": str(project.id),
            "exp": now + timedelta(minutes=5),
            **override,
        }
        return jwt.encode(claims, secret, settings.jwt_algorithm)

    assert get(client, f"/preview/{token()}").status_code == 200
    bodies = {
        get(client, f"/preview/{token(exp=datetime.now(UTC) - timedelta(minutes=1))}").text,
        get(client, f"/preview/{token(token_type='access')}").text,
        get(client, f"/preview/{token(res='users')}").text,
        get(
            client,
            f"/preview/{wrong_key_token}",
        ).text,
        get(client, "/preview/garbage").text,
    }
    statuses = {
        get(client, "/preview/garbage").status_code,
        get(client, f"/preview/{token(res='users')}").status_code,
    }
    assert statuses == {404}
    assert len({b.split('"request_id"')[0] for b in bodies}) == 1  # same body for every failure
