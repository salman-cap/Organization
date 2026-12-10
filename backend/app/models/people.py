"""Testimonials and team members (plan §3.3)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.db.mixins import PublicationMixin, UUIDPrimaryKeyMixin


class Testimonial(Base, UUIDPrimaryKeyMixin, TimestampMixin, PublicationMixin):
    """A client quote. Never public until approved, with the consent recorded (plan §6).

    Takes the publication workflow but has no slug or SEO fields: it is shown inside other
    pages, never at its own URL.
    """

    __tablename__ = "testimonials"
    __table_args__ = (
        # Approval without a recorded consent is rejected by the database itself.
        CheckConstraint(
            "NOT is_approved OR (approved_at IS NOT NULL "
            "AND consent_note IS NOT NULL AND length(trim(consent_note)) > 0)",
            name="ck_testimonials_approval_needs_consent",
        ),
        Index("ix_testimonials_public", "publication_state", "visibility", "is_approved"),
        Index("ix_testimonials_project_id", "project_id"),
    )

    author_name: Mapped[str] = mapped_column(String(200), nullable=False)
    author_role: Mapped[str | None] = mapped_column(String(200), nullable=True)
    company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    project_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    is_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    approved_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)


class TeamMember(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "team_members"
    __table_args__ = (Index("ix_team_members_public", "is_published", "sort_order"),)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    role_title: Mapped[str] = mapped_column(String(200), nullable=False)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_media_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=True
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    is_published: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
