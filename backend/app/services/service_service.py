"""Services offered: admin CRUD + workflow support and public reads (plan §4)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import NotFoundError, UnprocessableError
from app.models import Service, ServicePoint, User
from app.repositories.public_scope import public_scope
from app.schemas.content import ServiceCreate, ServicePatch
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

RESOURCE = "service"
NOT_NULL = {"name", "slug", "visibility", "sort_order"}


def completeness(item: Service) -> list[str]:
    return [] if (item.summary or "").strip() else ["summary"]


def _load(session: Session, service_id: UUID) -> Service:
    item = session.scalar(
        select(Service)
        .where(Service.id == service_id)
        .options(selectinload(Service.points), selectinload(Service.technologies))
    )
    if item is None:
        raise NotFoundError("Service not found.")
    return item


def admin_payload(item: Service) -> dict[str, Any]:
    data = admin_columns(item)
    data["points"] = [{"kind": p.kind, "body": p.body} for p in item.points]
    data["technologies"] = [technology_payload(t) for t in item.technologies]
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
        conditions.append(Service.name.ilike(like_pattern(q), escape="\\"))
    if state:
        conditions.append(Service.publication_state == state)
    if visibility:
        conditions.append(Service.visibility == visibility)
    total = int(session.scalar(select(func.count()).select_from(Service).where(*conditions)) or 0)
    items = session.scalars(
        select(Service)
        .where(*conditions)
        .options(selectinload(Service.points), selectinload(Service.technologies))
        .order_by(Service.sort_order, Service.name, Service.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return [admin_payload(i) for i in items], total


def get_admin(session: Session, service_id: UUID) -> dict[str, Any]:
    return admin_payload(_load(session, service_id))


def create(
    session: Session, payload: ServiceCreate, *, actor: User, request: Request
) -> dict[str, Any]:
    data = payload.model_dump(exclude_unset=True)
    check_write_rules(None, data, actor, RESOURCE)
    ensure_media_exist(session, {data["og_media_id"]} if data.get("og_media_id") else set())
    slug = data.pop("slug", None)
    if slug:
        ensure_slug_free(session, Service, slug, None)
    item = Service(**data, slug=slug or unique_slug(session, Service, data["name"]))
    item.created_by = item.updated_by = actor.id
    session.add(item)
    session.flush()
    _record_audit(
        session,
        action="service.create",
        actor_id=actor.id,
        entity_type="service",
        entity_id=item.id,
        request=request,
        metadata={"slug": item.slug},
    )
    session.commit()
    return admin_payload(_load(session, item.id))


def update(
    session: Session, service_id: UUID, payload: ServicePatch, *, actor: User, request: Request
) -> dict[str, Any]:
    item = _load(session, service_id)
    data = payload.model_dump(exclude_unset=True)
    check_write_rules(item, data, actor, RESOURCE)
    ensure_media_exist(session, {data["og_media_id"]} if data.get("og_media_id") else set())
    if data.get("slug"):
        ensure_slug_free(session, Service, data["slug"], item.id)
    assign(item, data, skip_none=NOT_NULL)
    item.updated_by = actor.id
    _record_audit(
        session,
        action="service.update",
        actor_id=actor.id,
        entity_type="service",
        entity_id=item.id,
        request=request,
        metadata={"fields": sorted(data)},
    )
    session.commit()
    return admin_payload(_load(session, item.id))


def replace_points(
    session: Session, service_id: UUID, items: list[Any], *, actor: User
) -> dict[str, Any]:
    item = _load(session, service_id)
    ensure_editable(item, actor, RESOURCE)
    item.points = [
        ServicePoint(kind=p.kind, body=p.body, sort_order=index) for index, p in enumerate(items)
    ]
    item.updated_by = actor.id
    session.commit()
    return admin_payload(_load(session, service_id))


def replace_technologies(
    session: Session, service_id: UUID, technology_ids: list[UUID], *, actor: User
) -> dict[str, Any]:
    item = _load(session, service_id)
    ensure_editable(item, actor, RESOURCE)
    item.technologies = load_technologies(session, technology_ids)
    item.updated_by = actor.id
    session.commit()
    return admin_payload(_load(session, service_id))


def reorder(session: Session, order: list[Any]) -> list[dict[str, Any]]:
    ids = [entry.id for entry in order]
    if len(set(ids)) != len(ids):
        raise UnprocessableError("Each service may appear once.")
    found = {s.id: s for s in session.scalars(select(Service).where(Service.id.in_(ids)))}
    if missing := [str(i) for i in ids if i not in found]:
        raise UnprocessableError("Some services do not exist.", details={"missing": missing})
    for entry in order:
        found[entry.id].sort_order = entry.sort_order
    session.commit()
    return list_admin(session, q=None, state=None, visibility=None, offset=0, limit=200)[0]


def delete(session: Session, service_id: UUID, *, actor: User, request: Request) -> None:
    item = get_or_404(session, Service, service_id, "Service")
    delete_item(session, item, entity_type="service", actor=actor, request=request, label="service")


# ---- public ----------------------------------------------------------------------------------


def _public_summary(item: Service) -> dict[str, Any]:
    return {
        "slug": item.slug,
        "name": item.name,
        "summary": item.summary,
        "icon_key": item.icon_key,
    }


def public_detail(item: Service, media: MediaLookup) -> dict[str, Any]:
    return {
        **_public_summary(item),
        "description": item.description,
        "points": [{"kind": p.kind, "body": p.body} for p in item.points],
        "technologies": sorted_public_technologies(item.technologies),
        "seo": {
            "title": item.seo_title,
            "description": item.seo_description,
            "og_image": media.out(item.og_media_id),
        },
    }


def list_public(session: Session) -> list[dict[str, Any]]:
    items = session.scalars(
        select(Service)
        .where(public_scope(Service))
        .order_by(Service.sort_order, Service.name, Service.id)
    ).all()
    return [_public_summary(i) for i in items]


def get_public(session: Session, storage: StorageBackend, slug: str) -> dict[str, Any]:
    item = session.scalar(
        select(Service)
        .where(Service.slug == slug, public_scope(Service))
        .options(selectinload(Service.points), selectinload(Service.technologies))
    )
    if item is None:
        raise NotFoundError("Service not found.")
    return public_detail(item, MediaLookup(session, storage, {item.og_media_id}))


def preview(session: Session, storage: StorageBackend, service_id: UUID) -> dict[str, Any]:
    item = _load(session, service_id)
    return public_detail(item, MediaLookup(session, storage, {item.og_media_id}))
