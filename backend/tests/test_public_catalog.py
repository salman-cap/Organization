"""Public products, updates, ongoing work, blog, testimonials, team and discovery feeds."""

from __future__ import annotations

import itertools
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from app.models import (
    Milestone,
    Tag,
    TeamMember,
    Testimonial,
)
from tests.factories import (
    add,
    make_category,
    make_media,
    make_post,
    make_product,
    make_project,
    make_technology,
    make_update,
    make_user,
    unique,
)
from tests.factories import make_blog_category as make_blog_category_row

CANARY = "CANARY-LEAK"
PAST = datetime(2025, 1, 1, tzinfo=UTC)
STATES = ("draft", "in_review", "published", "archived")
VISIBILITIES = ("public", "private")

# Every public route added in BE-6; test_public_content asserts the union of both files covers
# the whole /public route table, so a new route cannot ship without canary coverage.
CATALOG_PUBLIC_PATHS = {
    "/api/v1/public/products",
    "/api/v1/public/products/{slug}",
    "/api/v1/public/ongoing",
    "/api/v1/public/updates",
    "/api/v1/public/updates/{slug}",
    "/api/v1/public/blog/posts",
    "/api/v1/public/blog/posts/{slug}",
    "/api/v1/public/blog/categories",
    "/api/v1/public/blog/tags",
    "/api/v1/public/blog/feed.xml",
    "/api/v1/public/testimonials",
    "/api/v1/public/team",
    "/api/v1/public/seo/urls",
}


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


# --- Leak canary ----------------------------------------------------------------------------


@pytest.fixture
def canary(db: Session) -> dict[str, list[str]]:
    author = make_user(db, email=f"author-{CANARY}@example.com", full_name="Pat Author")
    category = make_blog_category_row(db, name="Visible Cat", slug="visible-cat")
    visible: dict[str, list[str]] = {"products": [], "updates": [], "posts": []}
    hidden: dict[str, list[str]] = {"products": [], "updates": [], "posts": []}
    private_project = make_project(
        db,
        name=f"{CANARY}-private-project",
        category_id=make_category(db).id,
        **exposure("published", "private"),
    )
    for state, vis in itertools.product(STATES, VISIBILITIES):
        is_live = (state, vis) == ("published", "public")
        label = "Visible" if is_live else f"{CANARY}-{state}-{vis}"
        product = make_product(db, name=f"{label} product", tagline=label, **exposure(state, vis))
        update = make_update(db, title=f"{label} update", description=label, **exposure(state, vis))
        post = make_post(
            db,
            title=f"{label} post",
            excerpt=label,
            body=f"<p>{label}</p>",
            author_id=author.id,
            category_id=category.id,
            **exposure(state, vis),
        )
        bucket = visible if is_live else hidden
        bucket["products"].append(product.slug)
        bucket["updates"].append(update.slug)
        bucket["posts"].append(post.slug)
    # a public update that points at a private project must not surface (or reveal it)
    linked = make_update(db, title="Linked to private", project_id=private_project.id, **live())
    hidden["updates"].append(linked.slug)
    future = datetime.now(UTC) + timedelta(days=30)
    for maker, key, kw in (
        (make_product, "products", {"name": f"{CANARY}-future"}),
        (make_update, "updates", {"title": f"{CANARY}-future"}),
        (make_post, "posts", {"title": f"{CANARY}-future", "author_id": author.id}),
    ):
        hidden[key].append(maker(db, **kw, **live(published_at=future)).slug)

    # testimonials: only approved + published + public is shown; consent notes never are
    for approved, state, vis in itertools.product((True, False), STATES, VISIBILITIES):
        is_live = (approved, state, vis) == (True, "published", "public")
        fields: dict[str, object] = {"is_approved": approved}
        if approved:
            fields |= {"approved_at": PAST, "consent_note": f"{CANARY}-consent"}
        add(
            db,
            Testimonial(
                author_name="Visible Author" if is_live else f"{CANARY}-{approved}-{state}-{vis}",
                quote="Great" if is_live else f"{CANARY}-quote",
                **exposure(state, vis),
                **fields,
            ),
        )
    for published in (True, False):
        add(
            db,
            TeamMember(
                name="Visible Member" if published else f"{CANARY}-unpublished",
                role_title="Engineer",
                is_published=published,
            ),
        )
    # ongoing: a private milestone on a public in-progress project
    building = make_project(
        db,
        name="Building",
        category_id=make_category(db).id,
        lifecycle_status="in_progress",
        **live(),
    )
    add(db, Milestone(project_id=building.id, title="Public step", state="next"))
    add(db, Milestone(project_id=building.id, title=f"{CANARY}-private-step", is_public=False))
    db.commit()
    return {f"visible_{k}": v for k, v in visible.items()} | {
        f"hidden_{k}": v for k, v in hidden.items()
    }


def test_leak_canary_across_catalog_endpoints(
    client: TestClient, canary: dict[str, list[str]]
) -> None:
    bodies: list[str] = []
    for url in (
        "/products",
        "/updates",
        "/ongoing",
        "/blog/posts",
        "/blog/categories",
        "/blog/tags",
        "/blog/feed.xml",
        "/testimonials",
        "/team",
        "/seo/urls",
    ):
        response = get(client, url)
        assert response.status_code == 200, url
        bodies.append(response.text)
    for resource, key in (
        ("products", "products"),
        ("updates", "updates"),
        ("blog/posts", "posts"),
    ):
        for slug in canary[f"visible_{key}"]:
            response = get(client, f"/{resource}/{slug}")
            assert response.status_code == 200, (resource, slug)
            bodies.append(response.text)
        for slug in canary[f"hidden_{key}"]:
            response = get(client, f"/{resource}/{slug}")
            assert response.status_code == 404, (resource, slug)
            bodies.append(response.text)

    everything = "\n".join(bodies)
    assert CANARY not in everything
    assert "consent_note" not in everything
    assert "author-" not in everything  # the author's email is never exposed
    assert "Pat Author" in everything  # ...only the display name


def test_lists_contain_exactly_the_live_items(
    client: TestClient, canary: dict[str, list[str]]
) -> None:
    for url, key in (("/products", "products"), ("/updates", "updates"), ("/blog/posts", "posts")):
        slugs = [i["slug"] for i in get(client, url).json()["data"]]
        assert slugs == canary[f"visible_{key}"], url
    assert [t["author_name"] for t in get(client, "/testimonials").json()["data"]] == [
        "Visible Author"
    ]
    assert [m["name"] for m in get(client, "/team").json()["data"]] == ["Visible Member"]


# --- Updates --------------------------------------------------------------------------------


def test_update_disappears_when_its_project_becomes_private(
    client: TestClient, db: Session
) -> None:
    project = make_project(db, name="Open", category_id=make_category(db).id, **live())
    update = make_update(db, title="News", project_id=project.id, **live())
    db.commit()
    shown = get(client, "/updates").json()["data"]
    assert [u["slug"] for u in shown] == [update.slug]
    assert shown[0]["project"]["slug"] == project.slug
    assert get(client, f"/updates/{update.slug}").status_code == 200

    project.visibility = "private"
    db.commit()
    assert get(client, "/updates").json()["data"] == []
    assert get(client, f"/updates/{update.slug}").status_code == 404
    assert get(client, "/seo/urls").json()["data"] == [
        u for u in get(client, "/seo/urls").json()["data"] if u["slug"] != update.slug
    ]
    assert update.slug not in get(client, "/seo/urls").text


def test_update_category_filter_and_pagination(client: TestClient, db: Session) -> None:
    for index in range(5):
        make_update(
            db,
            title=f"U{index}",
            category="milestone" if index < 2 else "company_news",
            **live(published_at=PAST + timedelta(days=index)),
        )
    db.commit()
    page = get(client, "/updates?category=company_news&page_size=2").json()
    assert page["meta"]["total"] == 3
    assert [u["title"] for u in page["data"]] == ["U4", "U3"]  # newest first
    assert get(client, "/updates?category=gossip").status_code == 422


# --- Ongoing --------------------------------------------------------------------------------


def test_ongoing_lists_public_in_progress_work_with_public_milestones(
    client: TestClient, canary: dict[str, list[str]], db: Session
) -> None:
    make_project(
        db, name="Done", category_id=make_category(db).id, lifecycle_status="completed", **live()
    )
    make_project(
        db,
        name="Secret build",
        category_id=make_category(db).id,
        lifecycle_status="in_progress",
        **exposure("published", "private"),
    )
    beta = make_product(db, name="BetaApp", status="beta", tagline="t", **live())
    make_product(db, name="Shipped", status="released", tagline="t", **live())
    add(db, Milestone(product_id=beta.id, title="Launch", state="planned"))
    db.commit()
    data = get(client, "/ongoing").json()["data"]
    assert [p["name"] for p in data["projects"]] == ["Building"]
    assert data["projects"][0]["milestones"] == [{"title": "Public step", "state": "next"}]
    # (the canary product "Visible product" is public and in development, so it is ongoing too)
    assert sorted(p["name"] for p in data["products"]) == ["BetaApp", "Visible product"]
    beta_item = next(p for p in data["products"] if p["name"] == "BetaApp")
    assert beta_item["milestones"] == [{"title": "Launch", "state": "planned"}]


# --- Products -------------------------------------------------------------------------------


def test_product_filters_and_detail(client: TestClient, db: Session) -> None:
    media, tech = make_media(db), make_technology(db)
    released = make_product(
        db, name="Released", status="released", tagline="r", logo_media_id=media.id, **live()
    )
    released.technologies = [tech]
    make_product(db, name="Building", status="in_development", tagline="b", **live())
    db.commit()
    assert [p["name"] for p in get(client, "/products?status=released").json()["data"]] == [
        "Released"
    ]
    assert get(client, "/products?status=nope").status_code == 422
    assert [p["name"] for p in get(client, "/products?q=build").json()["data"]] == ["Building"]
    detail = get(client, f"/products/{released.slug}").json()["data"]
    assert detail["logo"]["url"].startswith("/api/v1/public/media/")
    assert [t["slug"] for t in detail["technologies"]] == [tech.slug]


# --- Blog -----------------------------------------------------------------------------------


@pytest.fixture
def blog(db: Session) -> None:
    author = make_user(db, full_name="Sam Writer")
    tech = make_blog_category_row(db, name="Tech", slug="tech")
    life = make_blog_category_row(db, name="Life", slug="life")
    python = add(db, Tag(name="Python", slug="python"))
    rust = add(db, Tag(name="Rust", slug="rust"))
    for index, (title, category, tags) in enumerate(
        [
            ("Alpha", tech, [python]),
            ("Bravo", tech, [python, rust]),
            ("Charlie", life, [rust]),
            ("Delta", life, []),
        ]
    ):
        post = make_post(
            db,
            title=title,
            excerpt=f"{title} excerpt",
            body=f"<p>{title} body</p>",
            author_id=author.id,
            category_id=category.id,
            reading_minutes=2,
            **live(published_at=PAST + timedelta(days=index)),
        )
        post.tags = tags
    make_post(db, title="Hidden draft", author_id=author.id, category_id=tech.id)
    db.commit()


def test_blog_filters_sorting_pagination(client: TestClient, blog: None) -> None:
    def titles(query: str) -> list[str]:
        return [p["title"] for p in get(client, f"/blog/posts?{query}").json()["data"]]

    assert titles("") == ["Delta", "Charlie", "Bravo", "Alpha"]
    assert titles("category=tech") == ["Bravo", "Alpha"]
    assert titles("tag=rust") == ["Charlie", "Bravo"]
    assert titles("tag=python&category=tech&sort=title") == ["Alpha", "Bravo"]
    assert titles("tag=nope") == []
    assert titles("sort=title") == ["Alpha", "Bravo", "Charlie", "Delta"]
    page = get(client, "/blog/posts?page=2&page_size=3").json()
    assert [p["title"] for p in page["data"]] == ["Alpha"]
    assert page["meta"] == {"page": 2, "page_size": 3, "total": 4, "total_pages": 2}
    assert get(client, "/blog/posts?sort=author_id").status_code == 422
    assert titles("q=alpha") == ["Alpha"]
    for q in ("'", '"', "a & b", "%", "\\"):
        assert get(client, "/blog/posts", params={"q": q}).status_code == 200


def test_blog_detail_and_taxonomy_counts(client: TestClient, blog: None) -> None:
    posts = get(client, "/blog/posts").json()["data"]
    slug = next(p["slug"] for p in posts if p["title"] == "Bravo")
    detail = get(client, f"/blog/posts/{slug}").json()["data"]
    assert detail["author_name"] == "Sam Writer"
    assert [t["slug"] for t in detail["tags"]] == ["python", "rust"]
    assert detail["category"]["slug"] == "tech"
    assert detail["body"] == "<p>Bravo body</p>"
    cats = {c["slug"]: c["post_count"] for c in get(client, "/blog/categories").json()["data"]}
    assert cats == {"tech": 2, "life": 2}  # the draft is not counted
    tags = {t["slug"]: t["post_count"] for t in get(client, "/blog/tags").json()["data"]}
    assert tags == {"python": 2, "rust": 2}


def test_blog_full_text_search_weights_title(
    client: TestClient, db: Session, postgres_engine
) -> None:
    author = make_user(db)
    make_post(
        db,
        title="Quarterly review",
        excerpt="x",
        body="<p>mentions kubernetes once</p>",
        author_id=author.id,
        **live(),
    )
    make_post(
        db,
        title="Kubernetes guide",
        excerpt="x",
        body="<p>other</p>",
        author_id=author.id,
        **live(),
    )
    db.commit()
    titles = [p["title"] for p in get(client, "/blog/posts?q=kubernetes").json()["data"]]
    assert titles == ["Kubernetes guide", "Quarterly review"]


def test_rss_feed_is_valid_and_public_only(client: TestClient, blog: None, db: Session) -> None:
    author = make_user(db)
    make_post(
        db, title="Tom & Jerry <script>", excerpt="Fish & chips", author_id=author.id, **live()
    )
    db.commit()
    response = get(client, "/blog/feed.xml")
    assert response.headers["content-type"].startswith("application/rss+xml")
    root = ET.fromstring(response.content)  # noqa: S314  # our own feed, not untrusted input
    assert root.tag == "rss" and root.attrib["version"] == "2.0"
    channel = root.find("channel")
    assert channel is not None
    for required in ("title", "link", "description"):
        assert channel.findtext(required)
    items = channel.findall("item")
    titles = [i.findtext("title") for i in items]
    assert "Tom & Jerry <script>" in titles  # round-trips: properly escaped in the XML
    assert "Hidden draft" not in titles
    assert len(items) == 5
    first = items[0]
    assert first.findtext("link", "").startswith("http://localhost:5173/insights/")
    assert first.find("guid") is not None and first.findtext("pubDate")
    assert b"<script>" not in response.content  # escaped, not raw


# --- Testimonials, team, SEO urls -----------------------------------------------------------


def test_testimonial_project_only_named_when_public(client: TestClient, db: Session) -> None:
    category = make_category(db)
    public_project = make_project(db, name="Shown", category_id=category.id, **live())
    private_project = make_project(db, name="Hidden", category_id=category.id)
    for name, project in (("A", public_project), ("B", private_project)):
        add(
            db,
            Testimonial(
                author_name=name,
                quote="q",
                project_id=project.id,
                is_approved=True,
                approved_at=PAST,
                consent_note="ok",
                sort_order=0 if name == "A" else 1,
                **live(),
            ),
        )
    db.commit()
    data = get(client, "/testimonials").json()["data"]
    assert [t["author_name"] for t in data] == ["A", "B"]
    assert data[0]["project"]["name"] == "Shown"
    assert data[1]["project"] is None
    assert "Hidden" not in get(client, "/testimonials").text


def test_seo_urls_list_public_pages_only(client: TestClient, canary: dict[str, list[str]]) -> None:
    urls = get(client, "/seo/urls").json()["data"]
    by_resource = {u["resource"] for u in urls}
    assert {"products", "updates", "blog"} <= by_resource
    assert all(u["path"].startswith("/") and u["lastmod"] for u in urls)
    assert any(u["path"].startswith("/insights/") for u in urls)
    assert CANARY not in str(urls)


def test_catalog_lists_do_not_issue_per_item_queries(
    client: TestClient, db: Session, session_factory: sessionmaker[Session]
) -> None:
    author, media = make_user(db), make_media(db)
    category = make_blog_category_row(db)
    techs = [make_technology(db) for _ in range(2)]
    counter = {"n": 0}
    bind = session_factory.kw["bind"]

    def count(*_: object) -> None:
        counter["n"] += 1

    def measure(url: str) -> int:
        counter["n"] = 0
        event.listen(bind, "before_cursor_execute", count)
        try:
            assert get(client, url).status_code == 200
        finally:
            event.remove(bind, "before_cursor_execute", count)
        return counter["n"]

    def grow(n: int) -> None:
        for _ in range(n):
            project = make_project(db, category_id=make_category(db).id, **live())
            make_product(db, logo_media_id=media.id, **live()).technologies = techs
            make_update(db, project_id=project.id, cover_media_id=media.id, **live())
            post = make_post(
                db, author_id=author.id, category_id=category.id, cover_media_id=media.id, **live()
            )
            tag_name = unique("tag")
            post.tags = [add(db, Tag(name=tag_name, slug=tag_name))]
        db.commit()

    urls = ("/products", "/updates", "/blog/posts", "/ongoing", "/testimonials", "/seo/urls")
    grow(2)
    small = {u: measure(u) for u in urls}
    grow(8)
    large = {u: measure(u) for u in urls}
    assert small == large, {u: (small[u], large[u]) for u in urls if small[u] != large[u]}
