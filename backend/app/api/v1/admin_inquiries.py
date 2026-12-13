"""Admin inquiry triage (plan BE-7). Attachments are private and stream only through here."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.constants import INQUIRY_STATUSES
from app.core.errors import NotFoundError
from app.models.auth import User
from app.schemas import responses as out
from app.schemas.inquiries import InquiryUpdate, NoteCreate
from app.services import inquiry_service
from app.services.auth_service import permission_keys
from app.storage import StorageBackend, StorageNotFoundError, get_storage
from app.utils.pagination import Pagination, paginated

router = APIRouter(prefix="/admin/inquiries", tags=["admin-inquiries"])

_STATUS = f"^({'|'.join(INQUIRY_STATUSES)})$"
_ASSIGNEE = r"^(unassigned|[0-9a-fA-F-]{36})$"
_CHUNK = 64 * 1024


@router.get(
    "",
    dependencies=[Depends(require_permission("inquiry:read"))],
    response_model=out.page(out.InquirySummary),
)
def list_inquiries(
    pagination: Pagination,
    status_: Annotated[str | None, Query(alias="status", pattern=_STATUS)] = None,
    assignee: Annotated[str | None, Query(pattern=_ASSIGNEE)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: Annotated[datetime | None, Query()] = None,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    items, total = inquiry_service.list_inquiries(
        session,
        status=status_,
        assignee=assignee,
        q=q,
        created_from=from_,
        created_to=to,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return paginated(items, total, pagination)


@router.get(
    "/{inquiry_id}",
    dependencies=[Depends(require_permission("inquiry:read"))],
    response_model=out.one(out.InquiryDetail),
)
def get_inquiry(
    inquiry_id: UUID,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return {"data": inquiry_service.inquiry_detail(session, inquiry_id)}


@router.patch("/{inquiry_id}", response_model=out.one(out.InquiryDetail))
def update_inquiry(
    inquiry_id: UUID,
    payload: InquiryUpdate,
    request: Request,
    actor: User = Depends(require_permission("inquiry:write")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    # Changing status needs inquiry:write (the route guard); reassigning also needs inquiry:assign.
    changes = payload.model_dump(exclude_unset=True)
    return {
        "data": inquiry_service.update_inquiry(
            session,
            inquiry_id,
            changes=changes,
            actor=actor,
            can_assign="inquiry:assign" in permission_keys(actor),
            request=request,
        )
    }


@router.post(
    "/{inquiry_id}/notes",
    status_code=status.HTTP_201_CREATED,
    response_model=out.one(out.InquiryDetail),
)
def add_note(
    inquiry_id: UUID,
    payload: NoteCreate,
    request: Request,
    actor: User = Depends(require_permission("inquiry:write")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": inquiry_service.add_note(
            session, inquiry_id, body=payload.body, actor=actor, request=request
        )
    }


def _stream(storage: StorageBackend, key: str) -> Iterator[bytes]:
    handle = storage.open(key)
    try:
        while chunk := handle.read(_CHUNK):
            yield chunk
    finally:
        handle.close()


@router.get("/{inquiry_id}/attachments/{attachment_id}")
def download_attachment(
    inquiry_id: UUID,
    attachment_id: UUID,
    request: Request,
    actor: User = Depends(require_permission("inquiry:read")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
    storage: StorageBackend = Depends(get_storage),  # noqa: B008
) -> StreamingResponse:
    attachment = inquiry_service.get_attachment(session, inquiry_id, attachment_id)
    try:
        # Open before streaming so a missing object is a clean 404, not a broken response.
        storage.open(attachment.storage_key).close()
    except StorageNotFoundError:
        raise NotFoundError("Attachment not found.") from None
    inquiry_service.record_attachment_download(session, attachment, actor=actor, request=request)
    safe_name = attachment.original_name.encode("ascii", "replace").decode().replace('"', "_")
    return StreamingResponse(
        _stream(storage, attachment.storage_key),
        media_type=attachment.mime_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{safe_name}"; '
                f"filename*=UTF-8''{quote(attachment.original_name)}"
            ),
            "Content-Length": str(attachment.size_bytes),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
