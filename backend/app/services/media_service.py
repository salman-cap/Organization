from __future__ import annotations

import hashlib
import io
import logging
import re
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.db.base import Base
from app.media.errors import PayloadTooLargeError
from app.media.processing import process_image
from app.models import MediaAsset, User
from app.services.auth_service import _record_audit
from app.services.settings_service import referenced_media_ids
from app.storage import StorageBackend

logger = logging.getLogger(__name__)

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def clean_filename(name: str | None) -> str:
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = _CONTROL_CHARS.sub("", base).strip()
    return base[:255] or "upload"


def _keys_for(sha256: str, extension: str) -> tuple[str, str]:
    prefix = f"media/{sha256[:2]}/{sha256}"
    return prefix, f"{prefix}/original.{extension}"


def media_payload(
    asset: MediaAsset, storage: StorageBackend, usage_count: int | None = None
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": str(asset.id),
        "url": storage.public_url(asset.storage_key),
        "variants": {
            width: storage.public_url(key) for width, key in (asset.variants or {}).items()
        },
        "original_filename": asset.original_filename,
        "mime_type": asset.mime_type,
        "size_bytes": asset.size_bytes,
        "width": asset.width,
        "height": asset.height,
        "alt_text": asset.alt_text,
        "kind": asset.kind,
        "sha256": asset.sha256,
        "created_at": asset.created_at.isoformat() if asset.created_at else None,
    }
    if usage_count is not None:
        payload["usage_count"] = usage_count
    return payload


def _media_references() -> list[Any]:
    """Every column that references ``media_assets.id``, discovered from the model metadata.

    Deriving this from the foreign keys means new content tables are counted automatically
    and the delete guard cannot drift out of date.
    """
    target = MediaAsset.__table__.c.id
    return [
        column
        for table in Base.metadata.tables.values()
        for column in table.c
        if any(fk.column is target for fk in column.foreign_keys)
    ]


def usage_counts(session: Session, media_ids: list[UUID]) -> dict[UUID, int]:
    counts = dict.fromkeys(media_ids, 0)
    if not media_ids:
        return counts
    for column in _media_references():
        rows = session.execute(
            select(column, func.count()).where(column.in_(media_ids)).group_by(column)
        )
        for media_id, total in rows:
            counts[media_id] += total
    # Settings keep media ids inside JSON, which no foreign key describes.
    for media_id in referenced_media_ids(session):
        if media_id in counts:
            counts[media_id] += 1
    return counts


def upload_media(
    session: Session,
    storage: StorageBackend,
    *,
    data: bytes,
    filename: str | None,
    kind: str,
    alt_text: str | None,
    actor: User,
    request: Request,
    max_bytes: int,
    max_pixels: int,
) -> tuple[MediaAsset, bool]:
    """Validate, re-encode and store an image. Returns ``(asset, created)``.

    Identical content (same re-encoded bytes) is de-duplicated: the existing asset is returned.
    """
    if len(data) > max_bytes:
        raise PayloadTooLargeError(f"The file exceeds the {max_bytes // (1024 * 1024)} MB limit.")
    processed = process_image(data, allow_svg=kind == "logo", max_pixels=max_pixels)

    sha256 = hashlib.sha256(processed.data).hexdigest()
    existing = session.scalar(select(MediaAsset).where(MediaAsset.sha256 == sha256))
    if existing is not None:
        return existing, False

    prefix, original_key = _keys_for(sha256, processed.extension)
    variant_keys = {str(width): f"{prefix}/{width}.webp" for width in processed.variants}
    stored: list[str] = []
    try:
        storage.put(original_key, io.BytesIO(processed.data), processed.mime_type)
        stored.append(original_key)
        for width, blob in processed.variants.items():
            storage.put(variant_keys[str(width)], io.BytesIO(blob), "image/webp")
            stored.append(variant_keys[str(width)])

        asset = MediaAsset(
            storage_key=original_key,
            original_filename=clean_filename(filename),
            mime_type=processed.mime_type,
            size_bytes=len(processed.data),
            width=processed.width,
            height=processed.height,
            sha256=sha256,
            alt_text=alt_text,
            kind=kind,
            uploaded_by=actor.id,
            variants=variant_keys or None,
        )
        session.add(asset)
        session.flush()
        _record_audit(
            session,
            action="media.upload",
            actor_id=actor.id,
            entity_type="media_asset",
            entity_id=asset.id,
            request=request,
            metadata={"filename": asset.original_filename, "kind": kind, "sha256": sha256},
        )
        session.commit()
    except IntegrityError:
        # Two identical uploads raced; the other one won and owns the files.
        session.rollback()
        winner = session.scalar(select(MediaAsset).where(MediaAsset.sha256 == sha256))
        if winner is None:
            _discard(storage, stored)
            raise
        return winner, False
    except BaseException:
        session.rollback()
        _discard(storage, stored)
        raise
    return asset, True


def _discard(storage: StorageBackend, keys: list[str]) -> None:
    for key in keys:
        try:
            storage.delete(key)
        except Exception:  # noqa: BLE001 - cleanup must not mask the original error
            logger.warning("Could not remove orphaned object %s", key)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _filtered(kind: str | None, q: str | None) -> Select[tuple[MediaAsset]]:
    statement = select(MediaAsset)
    if kind:
        statement = statement.where(MediaAsset.kind == kind)
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        statement = statement.where(
            or_(
                MediaAsset.original_filename.ilike(pattern, escape="\\"),
                MediaAsset.alt_text.ilike(pattern, escape="\\"),
            )
        )
    return statement


def list_media(
    session: Session,
    storage: StorageBackend,
    *,
    kind: str | None,
    q: str | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    statement = _filtered(kind, q)
    total = int(session.scalar(select(func.count()).select_from(statement.subquery())) or 0)
    assets = session.scalars(
        statement.order_by(MediaAsset.created_at.desc(), MediaAsset.id).offset(offset).limit(limit)
    ).all()
    counts = usage_counts(session, [asset.id for asset in assets])
    return [media_payload(asset, storage, counts[asset.id]) for asset in assets], total


def get_asset(session: Session, media_id: UUID) -> MediaAsset:
    asset = session.get(MediaAsset, media_id)
    if asset is None:
        raise NotFoundError("Media not found.")
    return asset


def get_media(session: Session, storage: StorageBackend, media_id: UUID) -> dict[str, Any]:
    asset = get_asset(session, media_id)
    return media_payload(asset, storage, usage_counts(session, [asset.id])[asset.id])


def update_media(
    session: Session,
    storage: StorageBackend,
    media_id: UUID,
    *,
    changes: dict[str, Any],
) -> dict[str, Any]:
    asset = get_asset(session, media_id)
    for field_name, value in changes.items():
        setattr(asset, field_name, value)
    session.commit()
    return media_payload(asset, storage, usage_counts(session, [asset.id])[asset.id])


def delete_media(
    session: Session,
    storage: StorageBackend,
    media_id: UUID,
    *,
    actor: User,
    request: Request,
) -> None:
    asset = get_asset(session, media_id)
    in_use = usage_counts(session, [asset.id])[asset.id]
    if in_use:
        raise ConflictError(
            "This media is in use and cannot be deleted.", details={"usage_count": in_use}
        )
    keys = [asset.storage_key, *(asset.variants or {}).values()]
    _record_audit(
        session,
        action="media.delete",
        actor_id=actor.id,
        entity_type="media_asset",
        entity_id=asset.id,
        request=request,
        metadata={"filename": asset.original_filename, "sha256": asset.sha256},
    )
    session.delete(asset)
    try:
        session.commit()
    except IntegrityError as exc:  # a reference appeared after the check (RESTRICT FK)
        session.rollback()
        raise ConflictError("This media is in use and cannot be deleted.") from exc
    _discard(storage, keys)
