"""Inquiries: public lead capture and the admin triage workflow (plan BE-7).

Anti-abuse policy: every bot signal (honeypot, bad/too-fast/stale form token, captcha failure,
spam score) yields the *same* generic rejection so a bot learns nothing about which check it
tripped. Rate limits are the exception: they must tell honest users to wait (429 + Retry-After).
"""

from __future__ import annotations

import hashlib
import hmac
import io
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from fastapi import Request
from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, NotFoundError, PermissionDeniedError, UnprocessableError
from app.media.errors import PayloadTooLargeError, UnsupportedMediaError
from app.media.processing import process_image
from app.models import (
    AuditLog,
    Inquiry,
    InquiryAttachment,
    InquiryNote,
    InquiryStatusHistory,
    User,
)
from app.schemas.inquiries import InquiryForm
from app.services.auth_service import _record_audit
from app.services.captcha import CaptchaVerifier
from app.services.form_token import form_token_is_plausible
from app.services.mailer import Mailer
from app.storage import StorageBackend
from app.utils.net import client_ip

logger = logging.getLogger(__name__)

_REFERENCE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O/1/I/L lookalikes
_LINK = re.compile(r"(https?://|www\.)", re.IGNORECASE)
GENERIC_REJECTION = "We could not process your submission. Please try again."


class SubmissionRejectedError(AppError):
    status_code = 400
    code = "submission_rejected"


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"


def reject() -> SubmissionRejectedError:
    return SubmissionRejectedError(GENERIC_REJECTION)


# --------------------------------------------------------------------------- helpers


def hash_ip(ip: str | None) -> str | None:
    """Keyed hash: stable enough for rate limiting, not reversible to an address."""
    if ip is None:
        return None
    key = b"inquiry-ip:" + settings.jwt_secret_key.get_secret_value().encode()
    return hmac.new(key, ip.encode(), hashlib.sha256).hexdigest()


def new_reference_code() -> str:
    suffix = "".join(secrets.choice(_REFERENCE_ALPHABET) for _ in range(6))
    return f"SX-{datetime.now(UTC).year}-{suffix}"


def spam_score(form: InquiryForm) -> int:
    """Cheap heuristic, 0-100. Links in the body or name are the classic spam tell."""
    score = 25 * len(_LINK.findall(form.description))
    if _LINK.search(form.full_name) or (form.company and _LINK.search(form.company)):
        score += 40
    letters = [c for c in form.description if c.isalpha()]
    if len(letters) > 40 and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        score += 20
    return min(score, 100)


def _now() -> datetime:
    return datetime.now(UTC)


def _check_bot_signals(form: InquiryForm, captcha: CaptchaVerifier, ip: str | None) -> int:
    if form.website:  # honeypot
        raise reject()
    if not form_token_is_plausible(form.form_token):
        raise reject()
    if not captcha.verify(form.captcha_token, ip):
        raise reject()
    score = spam_score(form)
    if score >= settings.inquiry_spam_reject_score:
        raise reject()
    return score


def _enforce_db_limits(session: Session, *, ip_hash: str | None, email: str) -> None:
    window_start = _now() - timedelta(hours=1)
    checks = [
        (func.lower(Inquiry.email) == email.lower(), settings.inquiry_email_limit_per_hour),
    ]
    if ip_hash:
        checks.append((Inquiry.ip_hash == ip_hash, settings.inquiry_ip_limit_per_hour))
    for condition, limit in checks:
        recent = session.scalars(
            select(Inquiry.created_at)
            .where(condition, Inquiry.created_at >= window_start)
            .order_by(Inquiry.created_at)
        ).all()
        if len(recent) >= limit:
            oldest = recent[0]
            if oldest.tzinfo is None:
                oldest = oldest.replace(tzinfo=UTC)
            wait = max(1, int((oldest + timedelta(hours=1) - _now()).total_seconds()))
            raise RateLimitedError(
                "Too many requests. Please try again later.",
                headers={"Retry-After": str(wait)},
            )


def _find_duplicate(session: Session, form: InquiryForm) -> Inquiry | None:
    since = _now() - timedelta(hours=settings.inquiry_dedupe_hours)
    return session.scalars(
        select(Inquiry)
        .where(
            func.lower(Inquiry.email) == str(form.email).lower(),
            Inquiry.description == form.description,
            Inquiry.created_at >= since,
        )
        .limit(1)
    ).first()


# ------------------------------------------------------------------------- attachments


def _prepare_attachment(data: bytes, filename: str | None) -> tuple[bytes, str, str, str]:
    """Validate by content; returns (bytes to store, mime type, extension, display name)."""
    if len(data) > settings.inquiry_max_attachment_bytes:
        raise PayloadTooLargeError("The attachment is too large.")
    name = re.sub(r"[^\w.\- ]", "_", (filename or "attachment").replace("\\", "/").split("/")[-1])
    name = (name.strip() or "attachment")[:200]
    if data.startswith(b"%PDF-"):
        return data, "application/pdf", "pdf", name
    try:
        processed = process_image(data, allow_svg=False, max_pixels=settings.max_image_pixels)
    except UnsupportedMediaError:
        raise UnsupportedMediaError("Attachments must be a PDF, JPEG, PNG or WebP file.") from None
    return processed.data, processed.mime_type, processed.extension, name


# --------------------------------------------------------------------------- submission


def submit_inquiry(
    session: Session,
    storage: StorageBackend,
    mailer: Mailer,
    captcha: CaptchaVerifier,
    *,
    form: InquiryForm,
    attachment: tuple[bytes, str | None] | None,
    request: Request,
) -> str:
    """Persist a public inquiry; returns its reference code (also for a duplicate)."""
    ip = client_ip(request)
    score = _check_bot_signals(form, captcha, ip)
    ip_hash = hash_ip(ip)

    duplicate = _find_duplicate(session, form)
    if duplicate is not None:  # a double-click or retry: same reference, nothing new, no email
        return duplicate.reference_code
    _enforce_db_limits(session, ip_hash=ip_hash, email=str(form.email))

    prepared = _prepare_attachment(*attachment) if attachment else None
    now = _now()
    inquiry = Inquiry(
        id=uuid4(),
        reference_code="",
        full_name=form.full_name,
        email=str(form.email),
        phone=form.phone,
        company=form.company,
        project_type=form.project_type,
        budget_range=form.budget_range,
        description=form.description,
        preferred_contact=form.preferred_contact,
        status="new",
        consent_at=now,
        ip_hash=ip_hash,
        user_agent=request.headers.get("user-agent", "")[:255] or None,
        spam_score=Decimal(score),
        source_page=form.source_page,
    )
    inquiry.status_history.append(
        InquiryStatusHistory(from_status=None, to_status="new", changed_by=None)
    )
    stored_key: str | None = None
    if prepared is not None:
        data, mime, extension, display_name = prepared
        stored_key = f"private/inquiries/{inquiry.id.hex}/{secrets.token_hex(16)}.{extension}"
        storage.put(stored_key, io.BytesIO(data), mime, private=True)
        inquiry.attachments.append(
            InquiryAttachment(
                storage_key=stored_key,
                original_name=display_name,
                mime_type=mime,
                size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                scan_status="skipped",
            )
        )
    try:
        _persist_with_reference(session, inquiry)
    except BaseException:
        session.rollback()
        if stored_key:
            _discard(storage, [stored_key])
        raise
    _notify(mailer, inquiry)
    return inquiry.reference_code


def _persist_with_reference(session: Session, inquiry: Inquiry) -> None:
    for _ in range(5):
        inquiry.reference_code = new_reference_code()
        try:
            session.add(inquiry)
            session.commit()
            return
        except IntegrityError as exc:
            session.rollback()
            if "reference_code" not in str(exc.orig):
                raise
    raise RuntimeError("Could not allocate a unique inquiry reference code.")


def _notify(mailer: Mailer, inquiry: Inquiry) -> None:
    recipient = settings.inquiry_notification_email
    if not recipient:
        return
    link = f"{settings.frontend_base_url.rstrip('/')}/inquiries/{inquiry.id}"
    body = (
        f"A new inquiry {inquiry.reference_code} was submitted.\n"
        f"From: {inquiry.full_name} <{inquiry.email}>\n"
        f"Project type: {inquiry.project_type}\n\nOpen it in the admin: {link}\n"
    )
    try:
        mailer.send_notification(recipient, f"New inquiry {inquiry.reference_code}", body)
    except Exception:  # noqa: BLE001 - a mail outage must never lose or fail a lead
        logger.exception("Inquiry notification email failed for %s", inquiry.reference_code)


def _discard(storage: StorageBackend, keys: list[str]) -> None:
    for key in keys:
        try:
            storage.delete(key)
        except Exception:  # noqa: BLE001 - cleanup must not mask the original error
            logger.warning("Could not remove orphaned object %s", key)


# ------------------------------------------------------------------------------- admin


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _filtered(
    *,
    status: str | None,
    assignee: str | None,
    q: str | None,
    created_from: datetime | None,
    created_to: datetime | None,
) -> Select[tuple[Inquiry]]:
    statement = select(Inquiry)
    if status:
        statement = statement.where(Inquiry.status == status)
    if assignee == "unassigned":
        statement = statement.where(Inquiry.assigned_to.is_(None))
    elif assignee:
        statement = statement.where(Inquiry.assigned_to == UUID(assignee))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        statement = statement.where(
            or_(
                Inquiry.full_name.ilike(pattern, escape="\\"),
                Inquiry.email.ilike(pattern, escape="\\"),
                Inquiry.company.ilike(pattern, escape="\\"),
                Inquiry.reference_code.ilike(pattern, escape="\\"),
            )
        )
    if created_from:
        statement = statement.where(Inquiry.created_at >= created_from)
    if created_to:
        statement = statement.where(Inquiry.created_at <= created_to)
    return statement


def _summary(inquiry: Inquiry, attachment_count: int) -> dict[str, Any]:
    return {
        "id": str(inquiry.id),
        "reference_code": inquiry.reference_code,
        "full_name": inquiry.full_name,
        "email": inquiry.email,
        "company": inquiry.company,
        "project_type": inquiry.project_type,
        "status": inquiry.status,
        "assigned_to": str(inquiry.assigned_to) if inquiry.assigned_to else None,
        "attachment_count": attachment_count,
        "created_at": inquiry.created_at,
    }


def list_inquiries(
    session: Session,
    *,
    status: str | None,
    assignee: str | None,
    q: str | None,
    created_from: datetime | None,
    created_to: datetime | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    statement = _filtered(
        status=status, assignee=assignee, q=q, created_from=created_from, created_to=created_to
    )
    total = int(session.scalar(select(func.count()).select_from(statement.subquery())) or 0)
    rows = session.scalars(
        statement.order_by(Inquiry.created_at.desc(), Inquiry.id).offset(offset).limit(limit)
    ).all()
    counts = {
        inquiry_id: count
        for inquiry_id, count in session.execute(
            select(InquiryAttachment.inquiry_id, func.count())
            .where(InquiryAttachment.inquiry_id.in_([r.id for r in rows]))
            .group_by(InquiryAttachment.inquiry_id)
        ).tuples()
    }
    return [_summary(r, counts.get(r.id, 0)) for r in rows], total


def get_inquiry(session: Session, inquiry_id: UUID) -> Inquiry:
    inquiry = session.get(Inquiry, inquiry_id)
    if inquiry is None:
        raise NotFoundError("Inquiry not found.")
    return inquiry


def inquiry_detail(session: Session, inquiry_id: UUID) -> dict[str, Any]:
    inquiry = get_inquiry(session, inquiry_id)
    user_ids = {n.author_id for n in inquiry.notes}
    user_ids |= {h.changed_by for h in inquiry.status_history if h.changed_by}
    names: dict[UUID, str] = {}
    if user_ids:
        names = {
            user_id: full_name
            for user_id, full_name in session.execute(
                select(User.id, User.full_name).where(User.id.in_(user_ids))
            ).tuples()
        }
    # ip_hash and storage keys are deliberately not part of the admin payload.
    return {
        **_summary(inquiry, len(inquiry.attachments)),
        "phone": inquiry.phone,
        "budget_range": inquiry.budget_range,
        "description": inquiry.description,
        "preferred_contact": inquiry.preferred_contact,
        "consent_at": inquiry.consent_at,
        "source_page": inquiry.source_page,
        "spam_score": float(inquiry.spam_score) if inquiry.spam_score is not None else None,
        "notes": [
            {
                "id": str(n.id),
                "body": n.body,
                "author_id": str(n.author_id),
                "author_name": names.get(n.author_id),
                "created_at": n.created_at,
            }
            for n in inquiry.notes
        ],
        "status_history": [
            {
                "from_status": h.from_status,
                "to_status": h.to_status,
                "changed_by": str(h.changed_by) if h.changed_by else None,
                "changed_by_name": names.get(h.changed_by) if h.changed_by else None,
                "changed_at": h.changed_at,
            }
            for h in inquiry.status_history
        ],
        "attachments": [
            {
                "id": str(a.id),
                "original_name": a.original_name,
                "mime_type": a.mime_type,
                "size_bytes": a.size_bytes,
                "scan_status": a.scan_status,
                "created_at": a.created_at,
            }
            for a in inquiry.attachments
        ],
    }


def update_inquiry(
    session: Session,
    inquiry_id: UUID,
    *,
    changes: dict[str, Any],
    actor: User,
    can_assign: bool,
    request: Request,
) -> dict[str, Any]:
    inquiry = get_inquiry(session, inquiry_id)
    if "assigned_to" in changes and not can_assign:
        raise PermissionDeniedError("Permission denied")
    changed: dict[str, Any] = {}

    new_status = changes.get("status")
    if new_status and new_status != inquiry.status:
        session.add(
            InquiryStatusHistory(
                inquiry_id=inquiry.id,
                from_status=inquiry.status,
                to_status=new_status,
                changed_by=actor.id,
            )
        )
        changed["status"] = {"from": inquiry.status, "to": new_status}
        inquiry.status = new_status

    if "assigned_to" in changes and changes["assigned_to"] != inquiry.assigned_to:
        assignee_id: UUID | None = changes["assigned_to"]
        if assignee_id is not None:
            assignee = session.get(User, assignee_id)
            if assignee is None or not assignee.is_active:
                raise UnprocessableError("The assignee must be an active user.")
        changed["assigned_to"] = {
            "from": str(inquiry.assigned_to) if inquiry.assigned_to else None,
            "to": str(assignee_id) if assignee_id else None,
        }
        inquiry.assigned_to = assignee_id

    if changed:  # a no-op PATCH writes neither history nor audit rows
        _record_audit(
            session,
            action="inquiry.update",
            actor_id=actor.id,
            entity_type="inquiry",
            entity_id=inquiry.id,
            request=request,
            metadata=changed,
        )
        session.commit()
    return inquiry_detail(session, inquiry_id)


def add_note(
    session: Session, inquiry_id: UUID, *, body: str, actor: User, request: Request
) -> dict[str, Any]:
    inquiry = get_inquiry(session, inquiry_id)
    session.add(InquiryNote(inquiry_id=inquiry.id, author_id=actor.id, body=body))
    _record_audit(
        session,
        action="inquiry.note_add",
        actor_id=actor.id,
        entity_type="inquiry",
        entity_id=inquiry.id,
        request=request,
    )
    session.commit()
    return inquiry_detail(session, inquiry_id)


def get_attachment(session: Session, inquiry_id: UUID, attachment_id: UUID) -> InquiryAttachment:
    attachment = session.get(InquiryAttachment, attachment_id)
    if attachment is None or attachment.inquiry_id != inquiry_id:
        raise NotFoundError("Attachment not found.")
    if attachment.scan_status == "infected":
        raise PermissionDeniedError(
            "This attachment was flagged as unsafe and cannot be downloaded."
        )
    return attachment


def record_attachment_download(
    session: Session, attachment: InquiryAttachment, *, actor: User, request: Request
) -> None:
    _record_audit(
        session,
        action="inquiry.attachment_download",
        actor_id=actor.id,
        entity_type="inquiry_attachment",
        entity_id=attachment.id,
        request=request,
        metadata={"inquiry_id": str(attachment.inquiry_id)},
    )
    session.commit()


# ------------------------------------------------------------------------------ purge


def purge_older_than(
    session: Session, storage: StorageBackend, *, days: int, execute: bool
) -> tuple[int, int]:
    """Delete inquiries (and their attachment files) older than ``days``.

    Returns (inquiries, attachments) affected. ``execute=False`` only counts.
    """
    cutoff = _now() - timedelta(days=days)
    inquiries = session.scalars(select(Inquiry).where(Inquiry.created_at < cutoff)).all()
    keys = [a.storage_key for i in inquiries for a in i.attachments]
    if not execute or not inquiries:
        return len(inquiries), len(keys)
    for key in keys:
        try:
            storage.delete(key)
        except Exception:  # noqa: BLE001
            logger.warning("Could not remove attachment object %s", key)
    for inquiry in inquiries:
        session.delete(inquiry)
    session.add(
        AuditLog(
            actor_id=None,
            action="inquiry.purge",
            entity_type="inquiry",
            entity_id=None,
            metadata_json={"older_than_days": days, "inquiries": len(inquiries)},
        )
    )
    session.commit()
    return len(inquiries), len(keys)
