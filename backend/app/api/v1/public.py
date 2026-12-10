from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from app.core.errors import NotFoundError
from app.storage import StorageBackend, StorageKeyError, StorageNotFoundError, get_storage
from app.storage.base import is_private, validate_key

router = APIRouter(prefix="/public", tags=["public"])


@router.get("/site")
async def get_site() -> dict[str, object]:
    return {
        "data": {
            "name": "Savexa",
            "tagline": "Product design and engineering studio",
            "brand": {"primary_color": "#0f172a", "accent_color": "#14b8a6"},
            "contact": {"email": "hello@savexa.com", "phone": "+1234567890"},
        }
    }


@router.get("/health")
async def public_health() -> dict[str, str]:
    return {"status": "ok"}


_MEDIA_TYPES = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "svg": "image/svg+xml",
}


@router.get("/media/{key:path}", include_in_schema=False)
def serve_media(key: str, storage: StorageBackend = Depends(get_storage)) -> Response:  # noqa: B008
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
    if extension == "svg":
        headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; sandbox"
        )
    return Response(
        body, media_type=_MEDIA_TYPES.get(extension, "application/octet-stream"), headers=headers
    )
