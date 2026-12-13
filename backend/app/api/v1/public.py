from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.public_cache import etag_matches, public_response
from app.core.errors import NotFoundError
from app.schemas import responses as out
from app.schemas.settings import PublicSite
from app.services import content_version, settings_service
from app.storage import StorageBackend, StorageKeyError, StorageNotFoundError, get_storage
from app.storage.base import is_private, validate_key

router = APIRouter(prefix="/public", tags=["public"])


@router.get("/site", response_model=out.one(PublicSite))
def get_site(
    request: Request,
    session: Session = Depends(get_db),  # noqa: B008
    storage: StorageBackend = Depends(get_storage),  # noqa: B008
) -> Response:
    site = settings_service.public_site(session, storage)
    site["content_version"] = content_version.current_version(session)
    return public_response(request, PublicSite, site)


@router.get("/health", response_model=out.StatusMessage)
async def public_health() -> dict[str, str]:
    return {"status": "ok"}


_MEDIA_TYPES = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "svg": "image/svg+xml",
}


@router.get("/media/{key:path}", include_in_schema=False)
def serve_media(
    key: str,
    request: Request,
    storage: StorageBackend = Depends(get_storage),  # noqa: B008
) -> Response:
    """Public, content-addressed media. Only ``media/...`` keys are reachable; anything else
    (notably ``private/...`` inquiry attachments) is indistinguishable from a missing file."""
    try:
        validate_key(key)
        if is_private(key) or not key.startswith("media/"):
            raise StorageKeyError(key)
        with storage.open(key) as handle:
            body = handle.read()
    except (StorageKeyError, StorageNotFoundError) as exc:
        raise NotFoundError("Not found.") from exc
    extension = key.rsplit(".", 1)[-1]
    headers = {
        "Cache-Control": "public, max-age=31536000, immutable",
        "X-Content-Type-Options": "nosniff",
    }
    # Keys are content-addressed, so the key itself identifies the bytes.
    headers["ETag"] = f'"{hashlib.sha256(key.encode()).hexdigest()[:32]}"'
    if etag_matches(request, headers["ETag"]):
        return Response(status_code=304, headers=headers)
    if extension == "svg":
        headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; sandbox"
        )
    return Response(
        body, media_type=_MEDIA_TYPES.get(extension, "application/octet-stream"), headers=headers
    )
