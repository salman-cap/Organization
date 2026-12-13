"""Public lead capture: a one-way write endpoint plus the form-token mint (plan BE-7)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import settings
from app.core.rate_limit import inquiry_burst_limiter
from app.media.errors import PayloadTooLargeError
from app.schemas import responses as out
from app.schemas.inquiries import InquiryForm
from app.services import inquiry_service
from app.services.captcha import CaptchaVerifier, get_captcha
from app.services.form_token import issue_form_token
from app.services.inquiry_service import RateLimitedError
from app.services.mailer import Mailer, get_mailer
from app.storage import StorageBackend, get_storage
from app.utils.net import client_ip

router = APIRouter(prefix="/public/inquiries", tags=["public-inquiries"])

_MULTIPART_OVERHEAD = 64 * 1024


def enforce_burst_limit(request: Request) -> None:
    """Cheap per-IP cap on *every* attempt (including rejected ones), before any real work."""
    key = client_ip(request) or "unknown"
    if not inquiry_burst_limiter.hit(
        key, limit=settings.inquiry_ip_burst_per_minute, window_seconds=60
    ):
        raise RateLimitedError(
            "Too many requests. Please try again later.", headers={"Retry-After": "60"}
        )


@router.get(
    "/form-token",
    dependencies=[Depends(enforce_burst_limit)],
    response_model=out.one(out.FormToken),
)
def form_token() -> dict[str, Any]:
    return {"data": {"form_token": issue_form_token()}}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_burst_limit)],
    response_model=out.one(out.InquiryReceipt),
)
def create_inquiry(
    request: Request,
    form: Annotated[InquiryForm, Form()],
    attachment: Annotated[UploadFile | None, File()] = None,
    session: Session = Depends(get_db),  # noqa: B008
    storage: StorageBackend = Depends(get_storage),  # noqa: B008
    mailer: Mailer = Depends(get_mailer),  # noqa: B008
    captcha: CaptchaVerifier = Depends(get_captcha),  # noqa: B008
) -> dict[str, Any]:
    declared = request.headers.get("content-length")
    if (
        declared
        and declared.isdigit()
        and int(declared) > (settings.inquiry_max_attachment_bytes + _MULTIPART_OVERHEAD)
    ):
        raise PayloadTooLargeError("The attachment is too large.")
    upload: tuple[bytes, str | None] | None = None
    if attachment is not None and attachment.filename:
        data = attachment.file.read(settings.inquiry_max_attachment_bytes + 1)
        if data:
            upload = (data, attachment.filename)
    reference = inquiry_service.submit_inquiry(
        session, storage, mailer, captcha, form=form, attachment=upload, request=request
    )
    return {"data": {"reference_code": reference}}
