"""Products: admin CRUD, features/media/technologies/milestones, and public reads."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import NotFoundError
from app.models import Product, ProductFeature, ProductMedia, User
from app.repositories.public_scope import public_scope
from app.services.content_common import (
    MediaLookup,
    admin_columns,
    ensure_editable,
    ensure_media_exist,
    like_pattern,
    load_technologies,
    sorted_public_technologies,
    technology_payload,
)
from app.services.crud import Crud
from app.storage import StorageBackend

RESOURCE = "product"


def completeness(item: Product) -> list[str]:
    return [] if (item.tagline or "").strip() else ["tagline"]


def payload(item: Product) -> dict[str, Any]:
    data = admin_columns(item)
    data["features"] = [{"title": f.title, "description": f.description} for f in item.features]
    data["technologies"] = [technology_payload(t) for t in item.technologies]
    data["media"] = [
        {"media_id": str(m.media_id), "caption": m.caption, "alt_text": m.alt_text}
        for m in item.media
    ]
    return data


crud = Crud(
    model=Product,
    resource=RESOURCE,
    label="Product",
    name_attr="name",
    not_null={"name", "slug", "visibility", "status"},
    payload=payload,
    loaders=[
        selectinload(Product.features),
        selectinload(Product.technologies),
        selectinload(Product.media),
    ],
    media_fields=("logo_media_id", "og_media_id"),
)


def list_admin(
    session: Session,
    *,
    q: str | None,
    state: str | None,
    visibility: str | None,
    status: str | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    conditions: list[Any] = []
    if q:
        conditions.append(Product.name.ilike(like_pattern(q), escape="\\"))
    if state:
        conditions.append(Product.publication_state == state)
    if visibility:
        conditions.append(Product.visibility == visibility)
    if status:
        conditions.append(Product.status == status)
    return crud.list_admin(
        session, conditions, [Product.updated_at.desc(), Product.id], offset, limit
    )


def replace_features(
    session: Session, product_id: UUID, items: list[Any], *, actor: User
) -> dict[str, Any]:
    item = crud.load(session, product_id)
    ensure_editable(item, actor, RESOURCE)
    item.features = [
        ProductFeature(title=f.title, description=f.description, sort_order=index)
        for index, f in enumerate(items)
    ]
    item.updated_by = actor.id
    session.commit()
    return crud.get_admin(session, product_id)


def replace_media(
    session: Session, product_id: UUID, items: list[Any], *, actor: User
) -> dict[str, Any]:
    item = crud.load(session, product_id)
    ensure_editable(item, actor, RESOURCE)
    ensure_media_exist(session, {m.media_id for m in items})
    item.media = [
        ProductMedia(media_id=m.media_id, caption=m.caption, alt_text=m.alt_text, sort_order=index)
        for index, m in enumerate(items)
    ]
    item.updated_by = actor.id
    session.commit()
    return crud.get_admin(session, product_id)


def replace_technologies(
    session: Session, product_id: UUID, technology_ids: list[UUID], *, actor: User
) -> dict[str, Any]:
    item = crud.load(session, product_id)
    ensure_editable(item, actor, RESOURCE)
    item.technologies = load_technologies(session, technology_ids)
    item.updated_by = actor.id
    session.commit()
    return crud.get_admin(session, product_id)


# ---- public ----------------------------------------------------------------------------------


def _summary(p: Product, media: MediaLookup) -> dict[str, Any]:
    return {
        "slug": p.slug,
        "name": p.name,
        "tagline": p.tagline,
        "category": p.category,
        "status": p.status,
        "release_date": p.release_date,
        "logo": media.out(p.logo_media_id),
        "technologies": sorted_public_technologies(p.technologies),
    }


def _detail(p: Product, media: MediaLookup) -> dict[str, Any]:
    return {
        **_summary(p, media),
        "description": p.description,
        "features": [{"title": f.title, "description": f.description} for f in p.features],
        "media": [
            {
                "media": media.out(m.media_id, m.alt_text),
                "kind": "screenshot",
                "caption": m.caption,
                "alt_text": m.alt_text,
            }
            for m in p.media
            if media.out(m.media_id)
        ],
        "website_url": p.website_url,
        "docs_url": p.docs_url,
        "seo": {
            "title": p.seo_title,
            "description": p.seo_description,
            "og_image": media.out(p.og_media_id),
        },
    }


def _ids(items: list[Product], *, detail: bool) -> set[UUID | None]:
    ids: set[UUID | None] = {p.logo_media_id for p in items}
    if detail:
        for p in items:
            ids.add(p.og_media_id)
            ids |= {m.media_id for m in p.media}
    return ids


def list_public(
    session: Session,
    storage: StorageBackend,
    *,
    status: str | None,
    q: str | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    conditions: list[Any] = [public_scope(Product)]
    if status:
        conditions.append(Product.status == status)
    if q and q.strip():
        pattern = like_pattern(q)
        conditions.append(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                Product.tagline.ilike(pattern, escape="\\"),
            )
        )
    total = int(session.scalar(select(func.count()).select_from(Product).where(*conditions)) or 0)
    items = list(
        session.scalars(
            select(Product)
            .where(*conditions)
            .options(selectinload(Product.technologies))
            .order_by(Product.published_at.desc(), Product.id)
            .offset(offset)
            .limit(limit)
        ).all()
    )
    media = MediaLookup(session, storage, _ids(items, detail=False))
    return [_summary(p, media) for p in items], total


def get_public(session: Session, storage: StorageBackend, slug: str) -> dict[str, Any]:
    item = session.scalar(
        select(Product)
        .where(Product.slug == slug, public_scope(Product))
        .options(
            selectinload(Product.features),
            selectinload(Product.technologies),
            selectinload(Product.media),
        )
    )
    if item is None:
        raise NotFoundError("Product not found.")
    return _detail(item, MediaLookup(session, storage, _ids([item], detail=True)))


def preview(session: Session, storage: StorageBackend, product_id: UUID) -> dict[str, Any]:
    item = crud.load(session, product_id)
    return _detail(item, MediaLookup(session, storage, _ids([item], detail=True)))
