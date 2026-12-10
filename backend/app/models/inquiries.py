"""Inquiries and their private satellites (plan §3.3).

Everything here is private data. Nothing in this module may be reachable from a public
schema except the one-way ``POST /public/inquiries`` write.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    desc,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import (
    ATTACHMENT_SCAN_STATUSES,
    INQUIRY_CONTACT_METHODS,
    INQUIRY_MIN_DESCRIPTION_LENGTH,
    INQUIRY_PROJECT_TYPES,
    INQUIRY_STATUSES,
)
from app.db.base import Base, TimestampMixin
from app.db.mixins import UUIDPrimaryKeyMixin, in_check


class Inquiry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "inquiries"
    __table_args__ = (
        CheckConstraint(
            in_check("project_type", INQUIRY_PROJECT_TYPES), name="ck_inquiries_project_type"
        ),
        CheckConstraint(
            in_check("preferred_contact", INQUIRY_CONTACT_METHODS),
            name="ck_inquiries_preferred_contact",
        ),
        CheckConstraint(in_check("status", INQUIRY_STATUSES), name="ck_inquiries_status"),
        CheckConstraint(
            f"length(description) >= {INQUIRY_MIN_DESCRIPTION_LENGTH}",
            name="ck_inquiries_description_min_length",
        ),
        Index("ix_inquiries_status_created_at", "status", desc("created_at")),
        Index("ix_inquiries_assigned_to", "assigned_to"),
    )

    reference_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    project_type: Mapped[str] = mapped_column(String(30), nullable=False)
    budget_range: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    preferred_contact: Mapped[str] = mapped_column(
        String(20), default="email", server_default="email", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), default="new", server_default="new", nullable=False
    )
    assigned_to: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Consent to be contacted/stored is required to submit; recorded for the privacy trail.
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Only a hash of the IP is kept (plan §6).
    ip_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    spam_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    source_page: Mapped[str | None] = mapped_column(String(2048), nullable=True)

    notes: Mapped[list[InquiryNote]] = relationship(
        back_populates="inquiry",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="InquiryNote.created_at",
    )
    attachments: Mapped[list[InquiryAttachment]] = relationship(
        back_populates="inquiry", cascade="all, delete-orphan", passive_deletes=True
    )
    status_history: Mapped[list[InquiryStatusHistory]] = relationship(
        back_populates="inquiry",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="InquiryStatusHistory.changed_at",
    )


# Case-insensitive lookup of a requester's earlier inquiries (duplicate detection, triage).
Index("ix_inquiries_email_lower", func.lower(Inquiry.email))


class InquiryNote(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "inquiry_notes"
    __table_args__ = (Index("ix_inquiry_notes_inquiry_id", "inquiry_id"),)

    inquiry_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("inquiries.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)

    inquiry: Mapped[Inquiry] = relationship(back_populates="notes")


class InquiryAttachment(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Stored in PRIVATE storage; never exposed through public media URLs."""

    __tablename__ = "inquiry_attachments"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="ck_inquiry_attachments_size_positive"),
        CheckConstraint(
            in_check("scan_status", ATTACHMENT_SCAN_STATUSES),
            name="ck_inquiry_attachments_scan_status",
        ),
        Index("ix_inquiry_attachments_inquiry_id", "inquiry_id"),
    )

    inquiry_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("inquiries.id", ondelete="CASCADE"), nullable=False
    )
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(127), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    scan_status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending", nullable=False
    )

    inquiry: Mapped[Inquiry] = relationship(back_populates="attachments")


class InquiryStatusHistory(Base, UUIDPrimaryKeyMixin):
    """Append-only trail of status changes; ``from_status`` is NULL for the first entry."""

    __tablename__ = "inquiry_status_history"
    __table_args__ = (
        CheckConstraint(
            "from_status IS NULL OR " + in_check("from_status", INQUIRY_STATUSES),
            name="ck_inquiry_status_history_from_status",
        ),
        CheckConstraint(
            in_check("to_status", INQUIRY_STATUSES), name="ck_inquiry_status_history_to_status"
        ),
        Index("ix_inquiry_status_history_inquiry_id", "inquiry_id"),
    )

    inquiry_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("inquiries.id", ondelete="CASCADE"), nullable=False
    )
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    # NULL when the system (not a user) made the change, e.g. on public submission.
    changed_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    inquiry: Mapped[Inquiry] = relationship(back_populates="status_history")
