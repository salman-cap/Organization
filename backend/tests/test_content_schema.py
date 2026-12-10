"""Database-level guarantees for the content tables (plan §3, BE-2 verify list).

These run against PostgreSQL: they depend on enforced foreign keys, ``ON DELETE`` rules,
CHECK constraints and generated ``tsvector`` columns. Each asserts that the *database*
refuses bad data, independent of any application code.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.models import (
    BlogPost,
    CaseStudy,
    CaseStudyMedia,
    CaseStudyRelatedProject,
    CaseStudyResult,
    Milestone,
    PostTag,
    Product,
    ProductTechnology,
    Project,
    ProjectCategory,
    ProjectMedia,
    ProjectPoint,
    ProjectTechnology,
    Service,
    ServicePoint,
    Tag,
    Technology,
    Testimonial,
    Update,
    User,
)
from tests.factories import (
    add,
    make_blog_category,
    make_case_study,
    make_category,
    make_media,
    make_post,
    make_product,
    make_project,
    make_service,
    make_technology,
    make_update,
    make_user,
    rejected,
    unique,
)

NOW = datetime.now(UTC)


def count(session: Session, model: type, **where: Any) -> int:
    query = select(func.count()).select_from(model)
    for column, value in where.items():
        query = query.where(getattr(model, column) == value)
    return int(session.scalar(query) or 0)


# --- Shared content behaviour: every publishable table ------------------------------------

# model, builder(session) -> instance, has_slug
CONTENT_TABLES: dict[str, tuple[type, Callable[..., Any], bool]] = {
    "projects": (Project, make_project, True),
    "case_studies": (CaseStudy, make_case_study, True),
    "services": (Service, make_service, True),
    "products": (Product, make_product, True),
    "updates": (Update, make_update, True),
    "blog_posts": (BlogPost, make_post, True),
    "testimonials": (
        Testimonial,
        lambda s, **kw: add(s, Testimonial(author_name="A", quote="Great.", **kw)),
        False,
    ),
}
ALL_CONTENT = list(CONTENT_TABLES)
SLUGGED = [name for name, (_, _, has_slug) in CONTENT_TABLES.items() if has_slug]


@pytest.mark.parametrize("table", ALL_CONTENT)
def test_new_content_is_a_private_draft(pg: Session, table: str) -> None:
    _, build, _ = CONTENT_TABLES[table]
    row = build(pg)
    pg.refresh(row)
    assert (row.publication_state, row.visibility) == ("draft", "private")
    assert row.published_at is None


@pytest.mark.parametrize("table", ALL_CONTENT)
def test_invalid_publication_state_and_visibility_are_rejected(pg: Session, table: str) -> None:
    _, build, _ = CONTENT_TABLES[table]
    with rejected(pg, by=f"ck_{table}_publication_state"):
        build(pg, publication_state="live")
    with rejected(pg, by=f"ck_{table}_visibility"):
        build(pg, visibility="friends-only")


@pytest.mark.parametrize("table", ALL_CONTENT)
def test_published_content_requires_a_publish_timestamp(pg: Session, table: str) -> None:
    _, build, _ = CONTENT_TABLES[table]
    with rejected(pg, by=f"ck_{table}_published_has_timestamp"):
        build(pg, publication_state="published")
    published = build(pg, publication_state="published", published_at=NOW, visibility="public")
    assert published.publication_state == "published"


@pytest.mark.parametrize("table", SLUGGED)
def test_slugs_are_unique(pg: Session, table: str) -> None:
    _, build, _ = CONTENT_TABLES[table]
    build(pg, slug="same-slug")
    with rejected(pg, by=f"uq_{table}_slug"):
        build(pg, slug="same-slug")


# --- Projects ----------------------------------------------------------------------------


def test_project_lifecycle_status_is_constrained(pg: Session) -> None:
    for status in ("planned", "in_progress", "on_hold", "completed", "available_for_collaboration"):
        make_project(pg, lifecycle_status=status)
    with rejected(pg, by="ck_projects_lifecycle_status"):
        make_project(pg, lifecycle_status="abandoned")


def test_project_completion_cannot_precede_start(pg: Session) -> None:
    make_project(pg, started_on=date(2025, 1, 1), completed_on=date(2025, 6, 1))
    make_project(pg, started_on=date(2025, 1, 1))  # open-ended is fine
    with rejected(pg, by="ck_projects_dates_ordered"):
        make_project(pg, started_on=date(2025, 6, 1), completed_on=date(2025, 1, 1))


def test_client_cannot_be_shown_without_a_display_name(pg: Session) -> None:
    make_project(pg, client_name="Internal Co", show_client=False)
    make_project(pg, client_name="Internal Co", client_display_name="A retailer", show_client=True)
    with rejected(pg, by="ck_projects_show_client_needs_name"):
        make_project(pg, client_name="Internal Co", show_client=True)


def test_project_short_description_is_limited_to_160_characters(pg: Session) -> None:
    make_project(pg, short_description="x" * 160)
    with rejected(pg, by="value too long"):
        make_project(pg, short_description="x" * 161)


def test_project_requires_a_category(pg: Session) -> None:
    with rejected(pg, by="category_id"):
        add(pg, Project(name="No category", slug=unique("p")))


def test_category_in_use_cannot_be_deleted(pg: Session) -> None:
    category = make_category(pg)
    make_project(pg, category_id=category.id)
    with rejected(pg, by="projects_category_id_fkey"):
        pg.execute(delete(ProjectCategory).where(ProjectCategory.id == category.id))
    unused = make_category(pg)
    pg.execute(delete(ProjectCategory).where(ProjectCategory.id == unused.id))  # allowed


def test_technology_in_use_cannot_be_deleted(pg: Session) -> None:
    tech = make_technology(pg)
    project = make_project(pg)
    add(pg, ProjectTechnology(project_id=project.id, technology_id=tech.id))
    with rejected(pg, by="project_technologies_technology_id_fkey"):
        pg.execute(delete(Technology).where(Technology.id == tech.id))


def test_media_in_use_cannot_be_deleted(pg: Session) -> None:
    cover, gallery, og = make_media(pg), make_media(pg), make_media(pg)
    project = make_project(pg, cover_media_id=cover.id, og_media_id=og.id)
    add(pg, ProjectMedia(project_id=project.id, media_id=gallery.id))
    from app.models import MediaAsset

    for media in (cover, gallery, og):
        with rejected(pg, by='on table "media_assets"'):
            pg.execute(delete(MediaAsset).where(MediaAsset.id == media.id))
    unused = make_media(pg)
    pg.execute(delete(MediaAsset).where(MediaAsset.id == unused.id))  # allowed


def test_deleting_a_project_removes_its_owned_children_only(pg: Session) -> None:
    tech, media = make_technology(pg), make_media(pg)
    project = make_project(pg)
    add(pg, ProjectPoint(project_id=project.id, kind="objective", body="Ship it"))
    add(pg, ProjectTechnology(project_id=project.id, technology_id=tech.id))
    add(pg, ProjectMedia(project_id=project.id, media_id=media.id))
    add(pg, Milestone(project_id=project.id, title="Kick-off", state="completed"))
    case_study = make_case_study(pg, project_id=project.id)
    update = make_update(pg, project_id=project.id)
    pid = project.id

    pg.execute(delete(Project).where(Project.id == pid))
    pg.expire_all()

    assert count(pg, ProjectPoint, project_id=pid) == 0
    assert count(pg, ProjectTechnology, project_id=pid) == 0
    assert count(pg, ProjectMedia, project_id=pid) == 0
    assert count(pg, Milestone, project_id=pid) == 0
    # Shared records survive: the technology, the media asset, the write-up and the update.
    assert pg.get(Technology, tech.id) is not None
    assert pg.get(CaseStudy, case_study.id).project_id is None  # type: ignore[union-attr]
    assert pg.get(Update, update.id).project_id is None  # type: ignore[union-attr]


def test_project_point_kind_is_constrained(pg: Session) -> None:
    project = make_project(pg)
    for kind in ("objective", "challenge", "solution", "feature"):
        add(pg, ProjectPoint(project_id=project.id, kind=kind, body="x"))
    with rejected(pg, by="ck_project_points_kind"):
        add(pg, ProjectPoint(project_id=project.id, kind="wish", body="x"))


# --- Case studies ------------------------------------------------------------------------


def test_a_project_has_at_most_one_case_study(pg: Session) -> None:
    project = make_project(pg)
    make_case_study(pg, project_id=project.id)
    with rejected(pg, by="uq_case_studies_project_id"):
        make_case_study(pg, project_id=project.id)
    make_case_study(pg)  # standalone case studies (no project) are fine, more than one


def test_case_study_results_need_written_evidence(pg: Session) -> None:
    study = make_case_study(pg)
    add(
        pg,
        CaseStudyResult(
            case_study_id=study.id,
            label="Load time",
            value_text="-40%",
            evidence_note="Measured with WebPageTest, 2025-03.",
        ),
    )
    for blank in ("", "   "):
        with rejected(pg, by="ck_case_study_results_evidence_present"):
            add(
                pg,
                CaseStudyResult(
                    case_study_id=study.id, label="x", value_text="y", evidence_note=blank
                ),
            )


def test_new_results_start_unverified_and_unapproved(pg: Session) -> None:
    study = make_case_study(pg)
    result = add(
        pg,
        CaseStudyResult(case_study_id=study.id, label="a", value_text="b", evidence_note="proof"),
    )
    pg.refresh(result)
    assert result.verified_at is None and result.verified_by is None
    assert result.client_approved is False


def test_case_study_media_kind_and_related_project_uniqueness(pg: Session) -> None:
    study, media, project = make_case_study(pg), make_media(pg), make_project(pg)
    add(pg, CaseStudyMedia(case_study_id=study.id, media_id=media.id, kind="architecture"))
    with rejected(pg, by="ck_case_study_media_kind"):
        add(pg, CaseStudyMedia(case_study_id=study.id, media_id=media.id, kind="video"))
    add(pg, CaseStudyRelatedProject(case_study_id=study.id, project_id=project.id))
    with rejected(pg, by="case_study_related_projects_pkey"):
        add(pg, CaseStudyRelatedProject(case_study_id=study.id, project_id=project.id))


def test_deleting_a_case_study_removes_results_and_media_links(pg: Session) -> None:
    study, media = make_case_study(pg), make_media(pg)
    add(pg, CaseStudyResult(case_study_id=study.id, label="a", value_text="b", evidence_note="e"))
    add(pg, CaseStudyMedia(case_study_id=study.id, media_id=media.id))
    sid = study.id
    pg.execute(delete(CaseStudy).where(CaseStudy.id == sid))
    pg.expire_all()
    assert count(pg, CaseStudyResult, case_study_id=sid) == 0
    assert count(pg, CaseStudyMedia, case_study_id=sid) == 0


# --- Services, products, updates -----------------------------------------------------------


def test_service_points_and_cascade(pg: Session) -> None:
    service = make_service(pg)
    for kind in ("problem", "included", "process_step"):
        add(pg, ServicePoint(service_id=service.id, kind=kind, body="x"))
    with rejected(pg, by="ck_service_points_kind"):
        add(pg, ServicePoint(service_id=service.id, kind="bonus", body="x"))
    sid = service.id
    pg.execute(delete(Service).where(Service.id == sid))
    pg.expire_all()
    assert count(pg, ServicePoint, service_id=sid) == 0


def test_product_status_is_constrained_and_defaults_to_in_development(pg: Session) -> None:
    default = make_product(pg)
    pg.refresh(default)
    assert default.status == "in_development"
    for status in ("beta", "released", "maintenance", "discontinued"):
        make_product(pg, status=status)
    with rejected(pg, by="ck_products_status"):
        make_product(pg, status="vapourware")


def test_product_technology_link_restricts_technology_delete(pg: Session) -> None:
    tech, product = make_technology(pg), make_product(pg)
    add(pg, ProductTechnology(product_id=product.id, technology_id=tech.id))
    with rejected(pg, by="product_technologies_technology_id_fkey"):
        pg.execute(delete(Technology).where(Technology.id == tech.id))


def test_update_category_is_constrained(pg: Session) -> None:
    for category in (
        "project_update",
        "product_announcement",
        "company_news",
        "milestone",
        "new_service",
    ):
        make_update(pg, category=category)
    with rejected(pg, by="ck_updates_category"):
        make_update(pg, category="gossip")


def test_update_links_are_cleared_when_the_target_is_deleted(pg: Session) -> None:
    product = make_product(pg)
    update = make_update(pg, product_id=product.id)
    pg.execute(delete(Product).where(Product.id == product.id))
    pg.expire_all()
    assert pg.get(Update, update.id).product_id is None  # type: ignore[union-attr]


# --- Milestones --------------------------------------------------------------------------


def test_milestone_belongs_to_exactly_one_owner(pg: Session) -> None:
    project, product = make_project(pg), make_product(pg)
    add(pg, Milestone(project_id=project.id, title="a"))
    add(pg, Milestone(product_id=product.id, title="b"))
    with rejected(pg, by="ck_milestones_single_owner"):
        add(pg, Milestone(title="orphan"))
    with rejected(pg, by="ck_milestones_single_owner"):
        add(pg, Milestone(project_id=project.id, product_id=product.id, title="both"))
    with rejected(pg, by="ck_milestones_state"):
        add(pg, Milestone(project_id=project.id, title="c", state="finished"))


# --- Blog --------------------------------------------------------------------------------


def test_blog_author_and_category_are_protected_from_deletion(pg: Session) -> None:
    author, category = make_user(pg), make_blog_category(pg)
    make_post(pg, author_id=author.id, category_id=category.id)
    with rejected(pg, by='on table "users"'):
        pg.execute(delete(User).where(User.id == author.id))
    from app.models import BlogCategory

    with rejected(pg, by='on table "blog_categories"'):
        pg.execute(delete(BlogCategory).where(BlogCategory.id == category.id))


def test_blog_post_requires_an_author(pg: Session) -> None:
    with rejected(pg, by="author_id"):
        add(pg, BlogPost(title="Orphan", slug=unique("post")))


def test_blog_reading_time_must_be_positive(pg: Session) -> None:
    make_post(pg, reading_minutes=1)
    make_post(pg, reading_minutes=None)
    with rejected(pg, by="ck_blog_posts_reading_minutes_positive"):
        make_post(pg, reading_minutes=0)


def test_deleting_a_post_or_tag_only_removes_the_link(pg: Session) -> None:
    post = make_post(pg)
    keep, drop = (
        add(pg, Tag(name=unique("a"), slug=unique("a"))),
        add(pg, Tag(name=unique("b"), slug=unique("b"))),
    )
    add(pg, PostTag(post_id=post.id, tag_id=keep.id))
    add(pg, PostTag(post_id=post.id, tag_id=drop.id))
    pg.execute(delete(Tag).where(Tag.id == drop.id))
    pg.expire_all()
    assert count(pg, PostTag, post_id=post.id) == 1
    pg.execute(delete(BlogPost).where(BlogPost.id == post.id))
    pg.expire_all()
    assert count(pg, PostTag, post_id=post.id) == 0
    assert pg.get(Tag, keep.id) is not None


# --- Testimonials ------------------------------------------------------------------------


def test_testimonial_cannot_be_approved_without_recorded_consent(pg: Session) -> None:
    def build(**kw: Any) -> Testimonial:
        return add(pg, Testimonial(author_name="A", quote="Great.", **kw))  # type: ignore[no-any-return]

    build()  # unapproved by default
    build(is_approved=True, approved_at=NOW, consent_note="Written consent, email 2025-05-02")
    with rejected(pg, by="ck_testimonials_approval_needs_consent"):
        build(is_approved=True)
    with rejected(pg, by="ck_testimonials_approval_needs_consent"):
        build(is_approved=True, approved_at=NOW)  # no consent note
    with rejected(pg, by="ck_testimonials_approval_needs_consent"):
        build(is_approved=True, approved_at=NOW, consent_note="   ")  # blank note


# --- Full-text search --------------------------------------------------------------------


def _matches(session: Session, model: type, query: str) -> set[Any]:
    statement = select(model.id).where(  # type: ignore[attr-defined]
        model.search.op("@@")(func.websearch_to_tsquery("english", query))  # type: ignore[attr-defined]
    )
    return set(session.scalars(statement))


def test_project_search_matches_text_but_not_html_markup(pg: Session) -> None:
    project = make_project(
        pg,
        name="Warehouse dispatch platform",
        short_description="Routing for delivery fleets",
        industry="Logistics",
        description="<p>Built with <strong>careful</strong> engineering</p>",
    )
    assert project.id in _matches(pg, Project, "warehouse")  # name
    assert project.id in _matches(pg, Project, "routing")  # short description
    assert project.id in _matches(pg, Project, "logistics")  # industry
    assert project.id in _matches(pg, Project, "careful engineering")  # body text
    assert project.id not in _matches(pg, Project, "strong")  # tag name, not content
    assert project.id not in _matches(pg, Project, "unrelated")


def test_project_search_is_maintained_automatically_on_update(pg: Session) -> None:
    project = make_project(pg, name="Alpha")
    assert project.id not in _matches(pg, Project, "bravo")
    pg.execute(text("UPDATE projects SET name = 'Bravo' WHERE id = :id"), {"id": project.id})
    assert project.id in _matches(pg, Project, "bravo")
    assert project.id not in _matches(pg, Project, "alpha")


def test_search_ranks_a_title_hit_above_a_body_hit(pg: Session) -> None:
    in_name = make_project(pg, name="Telemetry dashboard")
    in_body = make_project(pg, name="Other", description="<p>Includes telemetry feeds</p>")
    rank = func.ts_rank(Project.search, func.websearch_to_tsquery("english", "telemetry"))
    ordered = list(
        pg.scalars(
            select(Project.id).where(Project.id.in_([in_name.id, in_body.id])).order_by(rank.desc())
        )
    )
    assert ordered == [in_name.id, in_body.id]


def test_blog_search_covers_title_excerpt_and_body(pg: Session) -> None:
    post = make_post(
        pg,
        title="Scaling PostgreSQL",
        excerpt="Indexes that matter",
        body="<h2>Partitioning</h2><p>Split big tables carefully.</p>",
    )
    assert post.id in _matches(pg, BlogPost, "postgresql")
    assert post.id in _matches(pg, BlogPost, "indexes")
    assert post.id in _matches(pg, BlogPost, "partitioning tables")
    assert post.id not in _matches(pg, BlogPost, "h2")


def test_search_columns_have_gin_indexes(pg: Session) -> None:
    rows = pg.execute(
        text(
            "SELECT indexname, indexdef FROM pg_indexes WHERE indexname IN "
            "('ix_projects_search', 'ix_blog_posts_search')"
        )
    ).all()
    assert {name for name, _ in rows} == {"ix_projects_search", "ix_blog_posts_search"}
    assert all("USING gin" in definition for _, definition in rows)


def test_timestamps_are_populated_by_the_database(pg: Session) -> None:
    project = make_project(pg)
    pg.refresh(project)
    assert project.created_at is not None and project.updated_at is not None
