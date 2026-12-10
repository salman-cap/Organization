"""Company/project/product updates and public milestones (plan §3.3, §4.2)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import MILESTONE_STATES, UPDATE_CATEGORIES
from app.db.base import Base, TimestampMixin
from app.db.mixins import ContentMixin, UUIDPrimaryKeyMixin, in_check


class Update(Base, UUIDPrimaryKeyMixin, TimestampMixin, ContentMixin):
    """A timeline entry. The rule that a public update may not link to a private project or
    product is a service-layer check (it depends on the *linked* row's state), not a
    constraint here."""

    __tablename__ = "updates"
    __table_args__ = (
        CheckConstraint(in_check("category", UPDATE_CATEGORIES), name="ck_updates_category"),
        Index("ix_updates_public", "publication_state", "visibility", "published_at"),
        Index("ix_updates_category", "category"),
        Index("ix_updates_project_id", "project_id"),
        Index("ix_updates_product_id", "product_id"),
    )

    title: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)  # sanitised HTML
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    cover_media_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=True
    )
    project_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    product_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )


class Milestone(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A progress step shown under "In progress now" (``GET /public/ongoing``).

    Not in the original §3.3 table list; added because the ongoing-work endpoint and the
    public UI need an owner-scoped list of milestones. Visibility is inherited from the
    owning project or product; ``is_public`` lets an editor keep internal steps private.
    """

    __tablename__ = "milestones"
    __table_args__ = (
        CheckConstraint(in_check("state", MILESTONE_STATES), name="ck_milestones_state"),
        # Exactly one owner.
        CheckConstraint(
            "(project_id IS NULL) <> (product_id IS NULL)", name="ck_milestones_single_owner"
        ),
        Index("ix_milestones_project_id", "project_id"),
        Index("ix_milestones_product_id", "product_id"),
    )

    project_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )
    product_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    state: Mapped[str] = mapped_column(
        String(20), default="planned", server_default="planned", nullable=False
    )
    is_public: Mapped[bool] = mapped_column(default=True, server_default="true", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
