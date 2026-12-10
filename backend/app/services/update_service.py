"""Updates (timeline entries) with the linked-entity disclosure guard (plan BE-6)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.models import Product, Project, Update
from app.repositories.public_scope import public_scope
from app.services.content_common import MediaLookup, admin_columns, like_pattern
from app.services.crud import Crud
from app.storage import StorageBackend

RESOURCE = "update"


def _ensure_exists(session: Session, model: Any, item_id: UUID | None, field: str) -> None:
    if item_id is not None and session.get(model, item_id) is None:
        raise UnprocessableError(f"Linked {field[:-3]} does not exist.", details={"field": field})


def _ensure_links_public(
    session: Session, project_id: UUID | None, product_id: UUID | None
) -> None:
    """A public update must not point at (and thereby reveal) a non-public project/product."""
    for model, item_id, label in (
        (Project, project_id, "project"),
        (Product, product_id, "product"),
    ):
        if item_id is None:
            continue
        public = session.scalar(
            select(func.count()).select_from(model).where(model.id == item_id, public_scope(model))
        )
        if not public:
            raise ConflictError(
                f"A public update cannot link to a {label} that is not public.",
                details={"field": f"{label}_id"},
            )


def guard_publish(session: Session, item: Update) -> None:
    if item.visibility == "public":
        _ensure_links_public(session, item.project_id, item.product_id)


def _validate(session: Session, item: Update | None, data: dict[str, Any]) -> None:
    _ensure_exists(session, Project, data.get("project_id"), "project_id")
    _ensure_exists(session, Product, data.get("product_id"), "product_id")
    state = item.publication_state if item else "draft"
    visibility = data.get("visibility") or (item.visibility if item else "private")
    project_id = data["project_id"] if "project_id" in data else (item.project_id if item else None)
    product_id = data["product_id"] if "product_id" in data else (item.product_id if item else None)
    if state == "published" and visibility == "public":
        _ensure_links_public(session, project_id, product_id)


def payload(item: Update) -> dict[str, Any]:
    return admin_columns(item)


crud = Crud(
    model=Update,
    resource=RESOURCE,
    label="Update",
    name_attr="title",
    not_null={"title", "slug", "visibility", "category"},
    payload=payload,
    media_fields=("cover_media_id", "og_media_id"),
    validate=_validate,
)


def completeness(item: Update) -> list[str]:
    return [] if (item.description or item.body or "").strip() else ["description"]


def list_admin(
    session: Session,
    *,
    q: str | None,
    state: str | None,
    visibility: str | None,
    category: str | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    conditions: list[Any] = []
    if q:
        conditions.append(Update.title.ilike(like_pattern(q), escape="\\"))
    if state:
        conditions.append(Update.publication_state == state)
    if visibility:
        conditions.append(Update.visibility == visibility)
    if category:
        conditions.append(Update.category == category)
    return crud.list_admin(
        session, conditions, [Update.updated_at.desc(), Update.id], offset, limit
    )


# ---- public ----------------------------------------------------------------------------------


def _public_conditions() -> list[Any]:
    """Public rule + the linked project/product (if any) must itself be public right now, so an
    update vanishes from public output the moment its project is made private."""
    return [
        public_scope(Update),
        or_(
            Update.project_id.is_(None),
            Update.project_id.in_(select(Project.id).where(public_scope(Project))),
        ),
        or_(
            Update.product_id.is_(None),
            Update.product_id.in_(select(Product.id).where(public_scope(Product))),
        ),
    ]


def _build(
    session: Session, storage: StorageBackend, items: list[Update], *, detail: bool
) -> list[dict[str, Any]]:
    projects = {
        p.id: p
        for p in session.scalars(
            select(Project).where(Project.id.in_({i.project_id for i in items if i.project_id}))
        )
    }
    products = {
        p.id: p
        for p in session.scalars(
            select(Product).where(Product.id.in_({i.product_id for i in items if i.product_id}))
        )
    }
    media_ids = {i.cover_media_id for i in items}
    media_ids |= {p.thumbnail_media_id for p in projects.values()}
    media_ids |= {p.logo_media_id for p in products.values()}
    if detail:
        media_ids |= {i.og_media_id for i in items}
    media = MediaLookup(session, storage, media_ids)
    out: list[dict[str, Any]] = []
    for u in items:
        project = projects.get(u.project_id) if u.project_id else None
        product = products.get(u.product_id) if u.product_id else None
        row: dict[str, Any] = {
            "slug": u.slug,
            "title": u.title,
            "description": u.description,
            "category": u.category,
            "published_at": u.published_at,
            "cover": media.out(u.cover_media_id),
            "project": (
                {
                    "slug": project.slug,
                    "name": project.name,
                    "short_description": project.short_description,
                    "thumbnail": media.out(project.thumbnail_media_id),
                }
                if project
                else None
            ),
            "product": (
                {
                    "slug": product.slug,
                    "name": product.name,
                    "tagline": product.tagline,
                    "logo": media.out(product.logo_media_id),
                }
                if product
                else None
            ),
        }
        if detail:
            row["body"] = u.body
            row["seo"] = {
                "title": u.seo_title,
                "description": u.seo_description,
                "og_image": media.out(u.og_media_id),
            }
        out.append(row)
    return out


def list_public(
    session: Session,
    storage: StorageBackend,
    *,
    category: str | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    conditions = _public_conditions()
    if category:
        conditions.append(Update.category == category)
    total = int(session.scalar(select(func.count()).select_from(Update).where(*conditions)) or 0)
    items = list(
        session.scalars(
            select(Update)
            .where(*conditions)
            .order_by(Update.published_at.desc(), Update.id)
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return _build(session, storage, items, detail=False), total


def get_public(session: Session, storage: StorageBackend, slug: str) -> dict[str, Any]:
    item = session.scalar(select(Update).where(Update.slug == slug, *_public_conditions()))
    if item is None:
        raise NotFoundError("Update not found.")
    return _build(session, storage, [item], detail=True)[0]


def preview(session: Session, storage: StorageBackend, update_id: UUID) -> dict[str, Any]:
    return _build(session, storage, [crud.load(session, update_id)], detail=True)[0]
