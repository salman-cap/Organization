"""Case studies: admin CRUD, evidence-backed results, and public reads (plan §4)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import NotFoundError, UnprocessableError
from app.models import CaseStudy, CaseStudyMedia, CaseStudyResult, Project, User
from app.repositories.public_scope import public_scope
from app.schemas.content import CaseStudyCreate, CaseStudyPatch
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
)
from app.storage import StorageBackend
from app.utils.slug import unique_slug

RESOURCE = "case_study"
NOT_NULL = {"title", "slug", "visibility"}


def completeness(item: CaseStudy) -> list[str]:
    return [] if (item.summary or "").strip() else ["summary"]


def _loaders() -> list[Any]:
    return [
        selectinload(CaseStudy.results),
        selectinload(CaseStudy.media),
        selectinload(CaseStudy.related_projects),
    ]


def _load(session: Session, case_study_id: UUID) -> CaseStudy:
    item = session.scalar(
        select(CaseStudy).where(CaseStudy.id == case_study_id).options(*_loaders())
    )
    if item is None:
        raise NotFoundError("Case study not found.")
    return item


def _ensure_project_free(session: Session, project_id: UUID, own_id: UUID | None) -> None:
    if session.get(Project, project_id) is None:
        raise UnprocessableError("Project does not exist.", details={"field": "project_id"})
    statement = (
        select(func.count()).select_from(CaseStudy).where(CaseStudy.project_id == project_id)
    )
    if own_id is not None:
        statement = statement.where(CaseStudy.id != own_id)
    if session.scalar(statement):
        raise UnprocessableError(
            "That project already has a case study.", details={"field": "project_id"}
        )


def _media_in_changes(data: dict[str, Any]) -> set[UUID]:
    return {data[k] for k in ("og_media_id", "architecture_media_id") if data.get(k)}


# ---- admin -----------------------------------------------------------------------------------


def admin_payload(item: CaseStudy) -> dict[str, Any]:
    data = admin_columns(item)
    data["results"] = [
        {
            "id": str(r.id),
            "label": r.label,
            "value_text": r.value_text,
            "evidence_note": r.evidence_note,
            "verified_by": str(r.verified_by) if r.verified_by else None,
            "verified_at": r.verified_at.isoformat() if r.verified_at else None,
            "client_approved": r.client_approved,
        }
        for r in item.results
    ]
    data["media"] = [
        {"media_id": str(m.media_id), "kind": m.kind, "caption": m.caption, "alt_text": m.alt_text}
        for m in item.media
    ]
    data["related_project_ids"] = [str(p.id) for p in item.related_projects]
    return data


def list_admin(
    session: Session,
    *,
    q: str | None,
    state: str | None,
    visibility: str | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    conditions: list[Any] = []
    if q:
        conditions.append(CaseStudy.title.ilike(like_pattern(q), escape="\\"))
    if state:
        conditions.append(CaseStudy.publication_state == state)
    if visibility:
        conditions.append(CaseStudy.visibility == visibility)
    total = int(session.scalar(select(func.count()).select_from(CaseStudy).where(*conditions)) or 0)
    items = session.scalars(
        select(CaseStudy)
        .where(*conditions)
        .options(*_loaders())
        .order_by(CaseStudy.updated_at.desc(), CaseStudy.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return [admin_payload(i) for i in items], total


def get_admin(session: Session, case_study_id: UUID) -> dict[str, Any]:
    return admin_payload(_load(session, case_study_id))


def create(
    session: Session, payload: CaseStudyCreate, *, actor: User, request: Request
) -> dict[str, Any]:
    data = payload.model_dump(exclude_unset=True)
    check_write_rules(None, data, actor, RESOURCE)
    ensure_media_exist(session, _media_in_changes(data))
    if data.get("project_id"):
        _ensure_project_free(session, data["project_id"], None)
    slug = data.pop("slug", None)
    if slug:
        ensure_slug_free(session, CaseStudy, slug, None)
    item = CaseStudy(**data, slug=slug or unique_slug(session, CaseStudy, data["title"]))
    item.created_by = item.updated_by = actor.id
    session.add(item)
    session.flush()
    _record_audit(
        session,
        action="case_study.create",
        actor_id=actor.id,
        entity_type="case_study",
        entity_id=item.id,
        request=request,
        metadata={"slug": item.slug},
    )
    session.commit()
    return admin_payload(_load(session, item.id))


def update(
    session: Session,
    case_study_id: UUID,
    payload: CaseStudyPatch,
    *,
    actor: User,
    request: Request,
) -> dict[str, Any]:
    item = _load(session, case_study_id)
    data = payload.model_dump(exclude_unset=True)
    check_write_rules(item, data, actor, RESOURCE)
    ensure_media_exist(session, _media_in_changes(data))
    if data.get("project_id"):
        _ensure_project_free(session, data["project_id"], item.id)
    if data.get("slug"):
        ensure_slug_free(session, CaseStudy, data["slug"], item.id)
    assign(item, data, skip_none=NOT_NULL)
    item.updated_by = actor.id
    _record_audit(
        session,
        action="case_study.update",
        actor_id=actor.id,
        entity_type="case_study",
        entity_id=item.id,
        request=request,
        metadata={"fields": sorted(data)},
    )
    session.commit()
    return admin_payload(_load(session, item.id))


def replace_results(
    session: Session, case_study_id: UUID, items: list[Any], *, actor: User
) -> dict[str, Any]:
    """Replace the results list. A result whose wording or evidence changes loses its
    verification and client approval, so nothing unverified can ride on an old sign-off."""
    item = _load(session, case_study_id)
    ensure_editable(item, actor, RESOURCE)
    existing = {r.id: r for r in item.results}
    updated: list[CaseStudyResult] = []
    for index, entry in enumerate(items):
        if entry.id is None:
            result = CaseStudyResult(case_study_id=item.id)
        elif entry.id in existing:
            result = existing[entry.id]
        else:
            raise UnprocessableError("Unknown result id.", details={"result_id": str(entry.id)})
        changed = (result.label, result.value_text, result.evidence_note) != (
            entry.label,
            entry.value_text,
            entry.evidence_note,
        )
        result.label, result.value_text, result.evidence_note = (
            entry.label,
            entry.value_text,
            entry.evidence_note,
        )
        result.sort_order = index
        if changed:
            result.verified_by = None
            result.verified_at = None
            result.client_approved = False
        updated.append(result)
    item.results = updated
    item.updated_by = actor.id
    session.commit()
    return admin_payload(_load(session, case_study_id))


def verify_result(
    session: Session,
    case_study_id: UUID,
    result_id: UUID,
    *,
    client_approved: bool,
    actor: User,
    request: Request,
) -> dict[str, Any]:
    item = _load(session, case_study_id)
    result = next((r for r in item.results if r.id == result_id), None)
    if result is None:
        raise NotFoundError("Result not found.")
    result.verified_by = actor.id
    result.verified_at = datetime.now(UTC)
    result.client_approved = client_approved
    _record_audit(
        session,
        action="case_study.result_verify",
        actor_id=actor.id,
        entity_type="case_study_result",
        entity_id=result.id,
        request=request,
        metadata={"case_study_id": str(item.id), "client_approved": client_approved},
    )
    session.commit()
    return admin_payload(_load(session, case_study_id))


def replace_media(
    session: Session, case_study_id: UUID, items: list[Any], *, actor: User
) -> dict[str, Any]:
    item = _load(session, case_study_id)
    ensure_editable(item, actor, RESOURCE)
    ensure_media_exist(session, {m.media_id for m in items})
    item.media = [
        CaseStudyMedia(
            media_id=m.media_id,
            kind=m.kind,
            caption=m.caption,
            alt_text=m.alt_text,
            sort_order=index,
        )
        for index, m in enumerate(items)
    ]
    item.updated_by = actor.id
    session.commit()
    return admin_payload(_load(session, case_study_id))


def replace_related_projects(
    session: Session, case_study_id: UUID, project_ids: list[UUID], *, actor: User
) -> dict[str, Any]:
    item = _load(session, case_study_id)
    ensure_editable(item, actor, RESOURCE)
    unique_ids = list(dict.fromkeys(project_ids))
    if item.project_id in unique_ids:
        raise UnprocessableError("A case study cannot list its own project as related.")
    found = {p.id: p for p in session.scalars(select(Project).where(Project.id.in_(unique_ids)))}
    if missing := [str(i) for i in unique_ids if i not in found]:
        raise UnprocessableError("Some projects do not exist.", details={"missing": missing})
    item.related_projects = [found[i] for i in unique_ids]
    item.updated_by = actor.id
    session.commit()
    return admin_payload(_load(session, case_study_id))


def delete(session: Session, case_study_id: UUID, *, actor: User, request: Request) -> None:
    item = get_or_404(session, CaseStudy, case_study_id, "Case study")
    delete_item(
        session, item, entity_type="case_study", actor=actor, request=request, label="case study"
    )


# ---- public ----------------------------------------------------------------------------------


def _media_ids(items: list[CaseStudy], *, detail: bool = False) -> set[UUID | None]:
    """Media a response needs; detail-only relations are never touched for lists (N+1)."""
    ids: set[UUID | None] = set()
    for c in items:
        projects = [c.project]
        if detail:
            ids |= {c.og_media_id, c.architecture_media_id}
            ids |= {m.media_id for m in c.media}
            projects += list(c.related_projects)
        ids |= {p.thumbnail_media_id for p in projects if p is not None}
    return ids


def _project_ref(project: Project, media: MediaLookup) -> dict[str, Any]:
    return {
        "slug": project.slug,
        "name": project.name,
        "short_description": project.short_description,
        "thumbnail": media.out(project.thumbnail_media_id),
    }


def _summary(c: CaseStudy, media: MediaLookup, project: Project | None) -> dict[str, Any]:
    return {
        "slug": c.slug,
        "title": c.title,
        "summary": c.summary,
        "published_at": c.published_at,
        "project": _project_ref(project, media) if project is not None else None,
    }


def _detail(
    c: CaseStudy, media: MediaLookup, project: Project | None, related: list[Project]
) -> dict[str, Any]:
    return {
        **_summary(c, media, project),
        "problem": c.problem,
        "challenges": c.challenges,
        "solution": c.solution,
        "architecture_html": c.architecture_html,
        "architecture_media": media.out(c.architecture_media_id),
        "process": c.process,
        "features": c.features,
        # Only results that were verified by staff AND approved by the client are public.
        "results": [
            {"label": r.label, "value_text": r.value_text}
            for r in c.results
            if r.verified_at is not None and r.client_approved
        ],
        "media": [
            {
                "media": media.out(m.media_id, m.alt_text),
                "kind": m.kind,
                "caption": m.caption,
                "alt_text": m.alt_text,
            }
            for m in c.media
            if media.out(m.media_id)
        ],
        "related_projects": [_project_ref(p, media) for p in related],
        "seo": {
            "title": c.seo_title,
            "description": c.seo_description,
            "og_image": media.out(c.og_media_id),
        },
    }


def list_public(
    session: Session, storage: StorageBackend, *, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    total = int(
        session.scalar(select(func.count()).select_from(CaseStudy).where(public_scope(CaseStudy)))
        or 0
    )
    items = list(
        session.scalars(
            select(CaseStudy)
            .where(public_scope(CaseStudy))
            .options(selectinload(CaseStudy.project.and_(public_scope(Project))))
            .order_by(CaseStudy.published_at.desc(), CaseStudy.id)
            .offset(offset)
            .limit(limit)
        ).all()
    )
    media = MediaLookup(session, storage, _media_ids(items))
    return [_summary(c, media, c.project) for c in items], total


def get_public(session: Session, storage: StorageBackend, slug: str) -> dict[str, Any]:
    item = session.scalar(
        select(CaseStudy)
        .where(CaseStudy.slug == slug, public_scope(CaseStudy))
        .options(
            selectinload(CaseStudy.results),
            selectinload(CaseStudy.media),
            # A private or unpublished project is never exposed through its case study.
            selectinload(CaseStudy.project.and_(public_scope(Project))),
            selectinload(CaseStudy.related_projects.and_(public_scope(Project))),
        )
    )
    if item is None:
        raise NotFoundError("Case study not found.")
    media = MediaLookup(session, storage, _media_ids([item], detail=True))
    return _detail(item, media, item.project, list(item.related_projects))


def preview(session: Session, storage: StorageBackend, case_study_id: UUID) -> dict[str, Any]:
    item = _load(session, case_study_id)
    project = session.scalar(
        select(Project).where(Project.id == item.project_id, public_scope(Project))
    )
    related = [
        p
        for p in session.scalars(
            select(Project).where(
                Project.id.in_([p.id for p in item.related_projects]), public_scope(Project)
            )
        )
    ]
    media = MediaLookup(session, storage, _media_ids([item], detail=True))
    return _detail(item, media, project, related)
