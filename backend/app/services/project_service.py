"""Projects: admin CRUD, child collections, and the public catalogue (plan §4)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import ColumnElement, desc, exists, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import NotFoundError, UnprocessableError
from app.models import (
    CaseStudy,
    Project,
    ProjectCategory,
    ProjectMedia,
    ProjectPoint,
    ProjectTechnology,
    Technology,
    User,
)
from app.repositories.public_scope import public_scope
from app.schemas.content import ProjectCreate, ProjectPatch
from app.services.auth_service import _record_audit
from app.services.content_common import (
    MediaLookup,
    admin_columns,
    assign,
    check_write_rules,
    delete_item,
    ensure_editable,
    ensure_media_exist,
    ensure_slug_free,
    get_or_404,
    like_pattern,
    load_technologies,
    sorted_public_technologies,
    technology_payload,
)
from app.storage import StorageBackend
from app.utils.slug import unique_slug

RESOURCE = "project"
NOT_NULL = {
    "name",
    "slug",
    "visibility",
    "category_id",
    "lifecycle_status",
    "show_client",
    "is_featured",
}
PUBLIC_SORTS = {
    "published_at": (Project.published_at, Project.id),
    "-published_at": (desc(Project.published_at), Project.id),
    "name": (Project.name, Project.id),
    "-name": (desc(Project.name), Project.id),
    "started_on": (Project.started_on.asc().nulls_last(), Project.id),
    "-started_on": (Project.started_on.desc().nulls_last(), Project.id),
}
SORT_PATTERN = "^-?(published_at|name|started_on)$"


def completeness(item: Project) -> list[str]:
    return [] if (item.short_description or "").strip() else ["short_description"]


def _loaders() -> list[Any]:
    return [
        joinedload(Project.category),
        selectinload(Project.points),
        selectinload(Project.technologies),
        selectinload(Project.media),
    ]


def _load(session: Session, project_id: UUID) -> Project:
    item = session.scalar(select(Project).where(Project.id == project_id).options(*_loaders()))
    if item is None:
        raise NotFoundError("Project not found.")
    return item


def _media_ids(items: list[Project], *, detail: bool = False) -> set[UUID | None]:
    """Media a response needs. The gallery and SEO image are detail-only: touching
    ``p.media`` on a list would lazy-load once per project (an N+1)."""
    ids: set[UUID | None] = set()
    for p in items:
        ids |= {p.cover_media_id, p.thumbnail_media_id}
        if detail:
            ids.add(p.og_media_id)
            ids |= {m.media_id for m in p.media}
    return ids


def _validate(item: Project) -> None:
    if item.started_on and item.completed_on and item.completed_on < item.started_on:
        raise UnprocessableError(
            "completed_on cannot be before started_on.", details={"field": "completed_on"}
        )
    if item.show_client and not item.client_display_name:
        raise UnprocessableError(
            "A client display name is required before the client can be shown publicly.",
            details={"field": "client_display_name"},
        )


def _media_in_changes(data: dict[str, Any]) -> set[UUID]:
    keys = ("cover_media_id", "thumbnail_media_id", "og_media_id")
    return {data[k] for k in keys if data.get(k)}


def _ensure_category(session: Session, category_id: UUID) -> None:
    if session.get(ProjectCategory, category_id) is None:
        raise UnprocessableError("Category does not exist.", details={"field": "category_id"})


# ---- admin -----------------------------------------------------------------------------------


def admin_payload(item: Project) -> dict[str, Any]:
    data = admin_columns(item)
    data["category"] = {"id": str(item.category.id), "name": item.category.name}
    data["points"] = [{"kind": p.kind, "body": p.body} for p in item.points]
    data["technologies"] = [technology_payload(t) for t in item.technologies]
    data["media"] = [
        {
            "media_id": str(m.media_id),
            "kind": m.role,
            "caption": m.caption,
            "alt_text": m.alt_text,
        }
        for m in item.media
    ]
    return data


def list_admin(
    session: Session,
    *,
    q: str | None,
    state: str | None,
    visibility: str | None,
    category_id: UUID | None,
    lifecycle_status: str | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    conditions: list[Any] = []
    if q:
        conditions.append(Project.name.ilike(like_pattern(q), escape="\\"))
    if state:
        conditions.append(Project.publication_state == state)
    if visibility:
        conditions.append(Project.visibility == visibility)
    if category_id:
        conditions.append(Project.category_id == category_id)
    if lifecycle_status:
        conditions.append(Project.lifecycle_status == lifecycle_status)
    total = int(session.scalar(select(func.count()).select_from(Project).where(*conditions)) or 0)
    items = session.scalars(
        select(Project)
        .where(*conditions)
        .options(*_loaders())
        .order_by(Project.updated_at.desc(), Project.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return [admin_payload(i) for i in items], total


def get_admin(session: Session, project_id: UUID) -> dict[str, Any]:
    return admin_payload(_load(session, project_id))


def create(
    session: Session, payload: ProjectCreate, *, actor: User, request: Request
) -> dict[str, Any]:
    data = payload.model_dump(exclude_unset=True)
    check_write_rules(None, data, actor, RESOURCE)
    _ensure_category(session, data["category_id"])
    ensure_media_exist(session, _media_in_changes(data))
    slug = data.pop("slug", None)
    if slug:
        ensure_slug_free(session, Project, slug, None)
    item = Project(**data, slug=slug or unique_slug(session, Project, data["name"]))
    _validate(item)
    item.created_by = item.updated_by = actor.id
    session.add(item)
    session.flush()
    _record_audit(
        session,
        action="project.create",
        actor_id=actor.id,
        entity_type="project",
        entity_id=item.id,
        request=request,
        metadata={"slug": item.slug},
    )
    session.commit()
    return admin_payload(_load(session, item.id))


def update(
    session: Session, project_id: UUID, payload: ProjectPatch, *, actor: User, request: Request
) -> dict[str, Any]:
    item = _load(session, project_id)
    data = payload.model_dump(exclude_unset=True)
    check_write_rules(item, data, actor, RESOURCE)
    if data.get("category_id"):
        _ensure_category(session, data["category_id"])
    ensure_media_exist(session, _media_in_changes(data))
    if data.get("slug"):
        ensure_slug_free(session, Project, data["slug"], item.id)
    assign(item, data, skip_none=NOT_NULL)
    _validate(item)
    item.updated_by = actor.id
    _record_audit(
        session,
        action="project.update",
        actor_id=actor.id,
        entity_type="project",
        entity_id=item.id,
        request=request,
        metadata={"fields": sorted(data)},
    )
    session.commit()
    return admin_payload(_load(session, item.id))


def replace_points(
    session: Session, project_id: UUID, items: list[Any], *, actor: User
) -> dict[str, Any]:
    item = _load(session, project_id)
    ensure_editable(item, actor, RESOURCE)
    item.points = [
        ProjectPoint(kind=p.kind, body=p.body, sort_order=index) for index, p in enumerate(items)
    ]
    item.updated_by = actor.id
    session.commit()
    return admin_payload(_load(session, project_id))


def replace_technologies(
    session: Session, project_id: UUID, technology_ids: list[UUID], *, actor: User
) -> dict[str, Any]:
    item = _load(session, project_id)
    ensure_editable(item, actor, RESOURCE)
    item.technologies = load_technologies(session, technology_ids)
    item.updated_by = actor.id
    session.commit()
    return admin_payload(_load(session, project_id))


def replace_media(
    session: Session, project_id: UUID, items: list[Any], *, actor: User
) -> dict[str, Any]:
    item = _load(session, project_id)
    ensure_editable(item, actor, RESOURCE)
    ensure_media_exist(session, {m.media_id for m in items})
    item.media = [
        ProjectMedia(
            media_id=m.media_id,
            role=m.kind,
            caption=m.caption,
            alt_text=m.alt_text,
            sort_order=index,
        )
        for index, m in enumerate(items)
    ]
    item.updated_by = actor.id
    session.commit()
    return admin_payload(_load(session, project_id))


def delete(session: Session, project_id: UUID, *, actor: User, request: Request) -> None:
    item = get_or_404(session, Project, project_id, "Project")
    delete_item(session, item, entity_type="project", actor=actor, request=request, label="project")


# ---- public ----------------------------------------------------------------------------------


def _ref(project: Project, media: MediaLookup) -> dict[str, Any]:
    return {
        "slug": project.slug,
        "name": project.name,
        "short_description": project.short_description,
        "thumbnail": media.out(project.thumbnail_media_id),
    }


def _summary(p: Project, media: MediaLookup) -> dict[str, Any]:
    return {
        "slug": p.slug,
        "name": p.name,
        "short_description": p.short_description,
        "category": {"id": str(p.category.id), "name": p.category.name, "slug": p.category.slug},
        "lifecycle_status": p.lifecycle_status,
        "started_on": p.started_on,
        "completed_on": p.completed_on,
        "industry": p.industry,
        # Only the approved display name, and only when the client agreed to be named.
        "client": p.client_display_name if p.show_client else None,
        "is_featured": p.is_featured,
        "published_at": p.published_at,
        "technologies": sorted_public_technologies(p.technologies),
        "cover": media.out(p.cover_media_id),
        "thumbnail": media.out(p.thumbnail_media_id),
    }


def _detail(p: Project, media: MediaLookup, case_study: CaseStudy | None) -> dict[str, Any]:
    return {
        **_summary(p, media),
        "description": p.description,
        "points": [{"kind": pt.kind, "body": pt.body} for pt in p.points],
        "media": [
            {
                "media": media.out(m.media_id, m.alt_text),
                "kind": m.role,
                "caption": m.caption,
                "alt_text": m.alt_text,
            }
            for m in p.media
            if media.out(m.media_id)
        ],
        "live_url": p.live_url,
        "repo_url": p.repo_url,
        "case_study": (
            {"slug": case_study.slug, "title": case_study.title, "summary": case_study.summary}
            if case_study is not None
            else None
        ),
        "seo": {
            "title": p.seo_title,
            "description": p.seo_description,
            "og_image": media.out(p.og_media_id),
        },
    }


def _public_filters(
    session: Session,
    *,
    q: str | None,
    category: str | None,
    status: str | None,
    technology: str | None,
    featured: bool | None,
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [public_scope(Project)]
    if category:
        conditions.append(
            Project.category_id.in_(
                select(ProjectCategory.id).where(ProjectCategory.slug == category)
            )
        )
    if status:
        conditions.append(Project.lifecycle_status == status)
    if technology:
        conditions.append(
            exists().where(
                ProjectTechnology.project_id == Project.id,
                ProjectTechnology.technology_id == Technology.id,
                Technology.slug == technology,
                Technology.is_published.is_(True),
            )
        )
    if featured is not None:
        conditions.append(Project.is_featured.is_(featured))
    if q and q.strip():
        if session.get_bind().dialect.name == "postgresql":
            conditions.append(
                Project.search.op("@@")(func.websearch_to_tsquery("english", q.strip()))
            )
        else:
            pattern = like_pattern(q)
            conditions.append(
                or_(
                    Project.name.ilike(pattern, escape="\\"),
                    Project.short_description.ilike(pattern, escape="\\"),
                    Project.industry.ilike(pattern, escape="\\"),
                )
            )
    return conditions


def list_public(
    session: Session,
    storage: StorageBackend,
    *,
    q: str | None,
    category: str | None,
    status: str | None,
    technology: str | None,
    featured: bool | None,
    sort: str | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    conditions = _public_filters(
        session, q=q, category=category, status=status, technology=technology, featured=featured
    )
    total = int(session.scalar(select(func.count()).select_from(Project).where(*conditions)) or 0)
    statement = (
        select(Project)
        .where(*conditions)
        .options(joinedload(Project.category), selectinload(Project.technologies))
    )
    ranked = bool(q and q.strip()) and session.get_bind().dialect.name == "postgresql"
    if sort:
        statement = statement.order_by(*PUBLIC_SORTS[sort])
    elif ranked:
        rank = func.ts_rank(Project.search, func.websearch_to_tsquery("english", (q or "").strip()))
        statement = statement.order_by(desc(rank), desc(Project.published_at), Project.id)
    else:
        statement = statement.order_by(*PUBLIC_SORTS["-published_at"])
    items = list(session.scalars(statement.offset(offset).limit(limit)).all())
    media = MediaLookup(session, storage, _media_ids(items))
    return [_summary(p, media) for p in items], total


def get_public(session: Session, storage: StorageBackend, slug: str) -> dict[str, Any]:
    item = session.scalar(
        select(Project)
        .where(Project.slug == slug, public_scope(Project))
        .options(
            joinedload(Project.category),
            selectinload(Project.points),
            selectinload(Project.technologies),
            selectinload(Project.media),
            # The linked case study only counts if it is itself public.
            selectinload(Project.case_study.and_(public_scope(CaseStudy))),
        )
    )
    if item is None:
        raise NotFoundError("Project not found.")
    return _detail(
        item, MediaLookup(session, storage, _media_ids([item], detail=True)), item.case_study
    )


def preview(session: Session, storage: StorageBackend, project_id: UUID) -> dict[str, Any]:
    item = _load(session, project_id)
    case_study = session.scalar(
        select(CaseStudy).where(CaseStudy.project_id == item.id, public_scope(CaseStudy))
    )
    return _detail(item, MediaLookup(session, storage, _media_ids([item], detail=True)), case_study)


def list_categories_public(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(
        select(ProjectCategory, func.count(Project.id))
        .join(Project, Project.category_id == ProjectCategory.id)
        .where(public_scope(Project))
        .group_by(ProjectCategory.id)
        .order_by(ProjectCategory.sort_order, ProjectCategory.name)
    ).all()
    return [{"id": str(c.id), "name": c.name, "slug": c.slug, "project_count": n} for c, n in rows]
