"""Technologies and project categories: simple admin CRUD plus public reads."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.models import ProjectCategory, Technology, User
from app.services.auth_service import _record_audit
from app.services.content_common import (
    admin_columns,
    assign,
    ensure_slug_free,
    like_pattern,
    technology_payload,
)
from app.utils.slug import unique_slug

TECHNOLOGY_GROUP_ORDER = ("frontend", "backend", "mobile", "database", "devops", "cloud", "ai")


def _get(session: Session, model: Any, item_id: UUID, label: str) -> Any:
    item = session.get(model, item_id)
    if item is None:
        raise NotFoundError(f"{label} not found.")
    return item


def _unique_name(session: Session, model: Any, name: str, exclude: UUID | None) -> None:
    statement = (
        select(func.count()).select_from(model).where(func.lower(model.name) == name.lower())
    )
    if exclude is not None:
        statement = statement.where(model.id != exclude)
    if session.scalar(statement):
        raise ConflictError("That name is already in use.", details={"name": name})


def _audit(
    session: Session, action: str, entity: str, item_id: UUID, actor: User, request: Request
) -> None:
    _record_audit(
        session,
        action=f"{entity}.{action}",
        actor_id=actor.id,
        entity_type=entity,
        entity_id=item_id,
        request=request,
    )


def _ordering(model: Any) -> list[Any]:
    return [*([model.sort_order] if hasattr(model, "sort_order") else []), model.name, model.id]


def _list(
    session: Session, model: Any, q: str | None, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    conditions = [model.name.ilike(like_pattern(q), escape="\\")] if q else []
    total = int(session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0)
    rows = session.scalars(
        select(model).where(*conditions).order_by(*_ordering(model)).offset(offset).limit(limit)
    ).all()
    return [admin_columns(r) for r in rows], total


def _create(
    session: Session, model: Any, label: str, data: dict[str, Any], actor: User, request: Request
) -> dict[str, Any]:
    _unique_name(session, model, data["name"], None)
    slug = data.pop("slug", None)
    if slug:
        ensure_slug_free(session, model, slug, None)
    item = model(**data, slug=slug or unique_slug(session, model, data["name"]))
    session.add(item)
    session.flush()
    _audit(session, "create", label, item.id, actor, request)
    session.commit()
    return admin_columns(item)


def _update(
    session: Session,
    model: Any,
    label: str,
    item_id: UUID,
    data: dict[str, Any],
    skip_none: set[str],
    actor: User,
    request: Request,
) -> dict[str, Any]:
    item = _get(session, model, item_id, label.replace("_", " ").capitalize())
    if data.get("name"):
        _unique_name(session, model, data["name"], item.id)
    if data.get("slug"):
        ensure_slug_free(session, model, data["slug"], item.id)
    assign(item, data, skip_none=skip_none)
    _audit(session, "update", label, item.id, actor, request)
    session.commit()
    return admin_columns(item)


def _delete(
    session: Session, model: Any, label: str, item_id: UUID, actor: User, request: Request
) -> None:
    item = _get(session, model, item_id, label.replace("_", " ").capitalize())
    _audit(session, "delete", label, item.id, actor, request)
    session.delete(item)
    try:
        session.commit()
    except IntegrityError as exc:  # RESTRICT foreign keys: still referenced by content
        session.rollback()
        raise ConflictError(
            f"This {label.replace('_', ' ')} is still in use and cannot be deleted."
        ) from exc


# ---- technologies ----------------------------------------------------------------------------

TECH_NOT_NULL = {"name", "slug", "technology_group", "is_published", "sort_order"}


def list_technologies(
    session: Session, q: str | None, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    return _list(session, Technology, q, offset, limit)


def get_technology(session: Session, item_id: UUID) -> dict[str, Any]:
    return admin_columns(_get(session, Technology, item_id, "Technology"))


def create_technology(
    session: Session, data: dict[str, Any], actor: User, request: Request
) -> dict[str, Any]:
    return _create(session, Technology, "technology", data, actor, request)


def update_technology(
    session: Session, item_id: UUID, data: dict[str, Any], actor: User, request: Request
) -> dict[str, Any]:
    return _update(session, Technology, "technology", item_id, data, TECH_NOT_NULL, actor, request)


def delete_technology(session: Session, item_id: UUID, actor: User, request: Request) -> None:
    _delete(session, Technology, "technology", item_id, actor, request)


def list_technologies_public(session: Session) -> list[dict[str, Any]]:
    techs = session.scalars(
        select(Technology)
        .where(Technology.is_published.is_(True))
        .order_by(Technology.sort_order, Technology.name)
    ).all()
    groups: dict[str, list[dict[str, Any]]] = {}
    for tech in techs:
        groups.setdefault(tech.technology_group, []).append(technology_payload(tech, public=True))
    return [
        {"group": name, "technologies": groups[name]}
        for name in TECHNOLOGY_GROUP_ORDER
        if groups.get(name)  # empty groups are omitted
    ]


# ---- project categories ----------------------------------------------------------------------

CATEGORY_NOT_NULL = {"name", "slug", "sort_order"}


def list_categories(
    session: Session, q: str | None, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    return _list(session, ProjectCategory, q, offset, limit)


def get_category(session: Session, item_id: UUID) -> dict[str, Any]:
    return admin_columns(_get(session, ProjectCategory, item_id, "Category"))


def create_category(
    session: Session, data: dict[str, Any], actor: User, request: Request
) -> dict[str, Any]:
    return _create(session, ProjectCategory, "project_category", data, actor, request)


def update_category(
    session: Session, item_id: UUID, data: dict[str, Any], actor: User, request: Request
) -> dict[str, Any]:
    return _update(
        session,
        ProjectCategory,
        "project_category",
        item_id,
        data,
        CATEGORY_NOT_NULL,
        actor,
        request,
    )


def delete_category(session: Session, item_id: UUID, actor: User, request: Request) -> None:
    _delete(session, ProjectCategory, "project_category", item_id, actor, request)


# ---- blog categories and tags (same shape: name + slug) ----------------------------------------


def _blog_models() -> dict[str, tuple[Any, str]]:
    from app.models import BlogCategory, Tag

    return {"category": (BlogCategory, "blog_category"), "tag": (Tag, "tag")}


def list_named(
    session: Session, kind: str, q: str | None, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    return _list(session, _blog_models()[kind][0], q, offset, limit)


def get_named(session: Session, kind: str, item_id: UUID) -> dict[str, Any]:
    model, _ = _blog_models()[kind]
    return admin_columns(_get(session, model, item_id, kind.capitalize()))


def create_named(
    session: Session, kind: str, data: dict[str, Any], actor: User, request: Request
) -> dict[str, Any]:
    model, label = _blog_models()[kind]
    return _create(session, model, label, data, actor, request)


def update_named(
    session: Session, kind: str, item_id: UUID, data: dict[str, Any], actor: User, request: Request
) -> dict[str, Any]:
    model, label = _blog_models()[kind]
    return _update(session, model, label, item_id, data, {"name", "slug"}, actor, request)


def delete_named(session: Session, kind: str, item_id: UUID, actor: User, request: Request) -> None:
    model, label = _blog_models()[kind]
    _delete(session, model, label, item_id, actor, request)
