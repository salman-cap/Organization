"""Helpers shared by the service, project and case-study services."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from app.core.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    UnprocessableError,
)
from app.models import MediaAsset, Technology, User
from app.services.auth_service import _record_audit, permission_keys
from app.storage import StorageBackend

HIDDEN_COLUMNS = frozenset({"search"})


def get_or_404(session: Session, model: Any, item_id: UUID, label: str) -> Any:
    item = session.get(model, item_id)
    if item is None:
        raise NotFoundError(f"{label} not found.")
    return item


def ensure_media_exist(session: Session, ids: set[UUID]) -> None:
    if not ids:
        return
    found = set(session.scalars(select(MediaAsset.id).where(MediaAsset.id.in_(ids))))
    if missing := ids - found:
        raise UnprocessableError(
            "Some media assets do not exist.",
            details={"missing_media_ids": sorted(str(m) for m in missing)},
        )


def load_technologies(session: Session, ids: list[UUID]) -> list[Technology]:
    unique_ids = list(dict.fromkeys(ids))
    found = {
        t.id: t for t in session.scalars(select(Technology).where(Technology.id.in_(unique_ids)))
    }
    if missing := [i for i in unique_ids if i not in found]:
        raise UnprocessableError(
            "Some technologies do not exist.",
            details={"missing_technology_ids": [str(m) for m in missing]},
        )
    return [found[i] for i in unique_ids]


def check_write_rules(
    item: Any | None,
    changes: dict[str, Any],
    actor: User,
    resource: str,
) -> None:
    """Role rules from plan §3.5: editing published content and changing visibility are
    Admin actions; an Editor may only touch drafts and items in review."""
    perms = set(permission_keys(actor))
    if item is not None and getattr(item, "publication_state", None) == "published":
        if f"{resource}:edit_published" not in perms:
            raise PermissionDeniedError("Editing published content requires additional permission.")
    if "visibility" in changes and changes["visibility"] is not None:
        current = item.visibility if item is not None else None
        if changes["visibility"] != current and f"{resource}:publish" not in perms:
            raise PermissionDeniedError("Changing visibility requires publish permission.")


def ensure_editable(item: Any, actor: User, resource: str) -> None:
    """Gate for child-collection edits (points, media, results...)."""
    check_write_rules(item, {}, actor, resource)


def assign(item: Any, changes: dict[str, Any], *, skip_none: set[str]) -> None:
    for name, value in changes.items():
        if value is None and name in skip_none:
            continue  # NOT NULL column: null in a PATCH means "leave unchanged"
        setattr(item, name, value)


def delete_item(
    session: Session,
    item: Any,
    *,
    entity_type: str,
    actor: User,
    request: Request,
    label: str,
) -> None:
    if getattr(item, "publication_state", None) == "published":
        raise ConflictError(f"A published {label} cannot be deleted. Archive it first.")
    _record_audit(
        session,
        action=f"{entity_type}.delete",
        actor_id=actor.id,
        entity_type=entity_type,
        entity_id=item.id,
        request=request,
        metadata={"slug": getattr(item, "slug", None)},
    )
    session.delete(item)
    session.commit()


def admin_columns(item: Any) -> dict[str, Any]:
    mapper = inspect(item).mapper
    raw = {
        attr.key: getattr(item, attr.key)
        for attr in mapper.column_attrs
        if attr.key not in HIDDEN_COLUMNS
    }
    return dict(jsonable_encoder(raw))


class MediaLookup:
    """Bulk-loads media rows once per request so serializers never query per item."""

    def __init__(self, session: Session, storage: StorageBackend, ids: set[UUID | None]) -> None:
        wanted = {i for i in ids if i is not None}
        self._storage = storage
        self._assets: dict[UUID, MediaAsset] = (
            {a.id: a for a in session.scalars(select(MediaAsset).where(MediaAsset.id.in_(wanted)))}
            if wanted
            else {}
        )

    def out(self, media_id: UUID | None, alt_text: str | None = None) -> dict[str, Any] | None:
        asset = self._assets.get(media_id) if media_id else None
        if asset is None:
            return None
        return {
            "id": str(asset.id),
            "url": self._storage.public_url(asset.storage_key),
            "variants": {
                str(width): self._storage.public_url(key)
                for width, key in (asset.variants or {}).items()
            },
            "mime_type": asset.mime_type,
            "width": asset.width,
            "height": asset.height,
            "alt_text": alt_text or asset.alt_text,
        }


def count_where(session: Session, model: Any, *conditions: Any) -> int:
    return int(session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0)


def ensure_slug_free(session: Session, model: Any, slug: str, exclude_id: UUID | None) -> None:
    statement = select(func.count()).select_from(model).where(model.slug == slug)
    if exclude_id is not None:
        statement = statement.where(model.id != exclude_id)
    if session.scalar(statement):
        raise ConflictError("That slug is already in use.", details={"slug": slug})


def technology_payload(tech: Technology, *, public: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": str(tech.id),
        "name": tech.name,
        "slug": tech.slug,
        "technology_group": tech.technology_group,
        "icon_key": tech.icon_key,
    }
    return data


def sorted_public_technologies(technologies: list[Technology]) -> list[dict[str, Any]]:
    visible = [t for t in technologies if t.is_published]
    visible.sort(key=lambda t: (t.technology_group, t.sort_order, t.name))
    return [technology_payload(t, public=True) for t in visible]


def like_pattern(text: str) -> str:
    escaped = text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
