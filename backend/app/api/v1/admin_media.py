from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.config import settings
from app.core.constants import MEDIA_KINDS
from app.media.errors import PayloadTooLargeError
from app.models.auth import User
from app.schemas import responses as out
from app.services import media_service
from app.storage import StorageBackend, get_storage
from app.utils.pagination import Pagination, paginated

router = APIRouter(prefix="/admin/media", tags=["admin-media"])

# Multipart framing adds a little to the file itself; this only short-circuits obvious abuse.
_MULTIPART_OVERHEAD = 64 * 1024


KIND_PATTERN = f"^({'|'.join(MEDIA_KINDS)})$"


class MediaUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alt_text: str | None = Field(default=None, max_length=500)
    kind: str | None = Field(default=None, pattern=KIND_PATTERN)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=out.one(out.MediaAdmin))
def upload(
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File()],
    kind: Annotated[str, Form(pattern=KIND_PATTERN)] = "other",
    alt_text: Annotated[str | None, Form(max_length=500)] = None,
    actor: User = Depends(require_permission("media:write")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
    storage: StorageBackend = Depends(get_storage),  # noqa: B008
) -> dict[str, Any]:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.max_upload_bytes + (
        _MULTIPART_OVERHEAD
    ):
        raise PayloadTooLargeError("The upload is too large.")
    # Read one byte past the limit so an oversized file is detected without buffering it all.
    data = file.file.read(settings.max_upload_bytes + 1)
    asset, created = media_service.upload_media(
        session,
        storage,
        data=data,
        filename=file.filename,
        kind=kind,
        alt_text=alt_text,
        actor=actor,
        request=request,
        max_bytes=settings.max_upload_bytes,
        max_pixels=settings.max_image_pixels,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return {"data": media_service.get_media(session, storage, asset.id)}


@router.get(
    "",
    dependencies=[Depends(require_permission("media:read"))],
    response_model=out.page(out.MediaAdmin),
)
def list_media(
    pagination: Pagination,
    kind: Annotated[str | None, Query(pattern=KIND_PATTERN)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    session: Session = Depends(get_db),  # noqa: B008
    storage: StorageBackend = Depends(get_storage),  # noqa: B008
) -> dict[str, Any]:
    items, total = media_service.list_media(
        session, storage, kind=kind, q=q, offset=pagination.offset, limit=pagination.limit
    )
    return paginated(items, total, pagination)


@router.get(
    "/{media_id}",
    dependencies=[Depends(require_permission("media:read"))],
    response_model=out.one(out.MediaAdmin),
)
def get_media(
    media_id: UUID,
    session: Session = Depends(get_db),  # noqa: B008
    storage: StorageBackend = Depends(get_storage),  # noqa: B008
) -> dict[str, Any]:
    return {"data": media_service.get_media(session, storage, media_id)}


@router.patch(
    "/{media_id}",
    dependencies=[Depends(require_permission("media:write"))],
    response_model=out.one(out.MediaAdmin),
)
def patch_media(
    media_id: UUID,
    payload: MediaUpdateRequest,
    session: Session = Depends(get_db),  # noqa: B008
    storage: StorageBackend = Depends(get_storage),  # noqa: B008
) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)
    if "kind" in changes and changes["kind"] is None:
        del changes["kind"]  # kind is NOT NULL; null means "leave unchanged"
    return {"data": media_service.update_media(session, storage, media_id, changes=changes)}


@router.delete("/{media_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_media(
    media_id: UUID,
    request: Request,
    actor: User = Depends(require_permission("media:delete")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
    storage: StorageBackend = Depends(get_storage),  # noqa: B008
) -> Response:
    media_service.delete_media(session, storage, media_id, actor=actor, request=request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
