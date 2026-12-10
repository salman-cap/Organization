"""Services offered (plan §3.3)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import SERVICE_POINT_KINDS
from app.db.base import Base, TimestampMixin
from app.db.mixins import ContentMixin, UUIDPrimaryKeyMixin, in_check
from app.models.taxonomy import Technology


class Service(Base, UUIDPrimaryKeyMixin, TimestampMixin, ContentMixin):
    __tablename__ = "services"
    __table_args__ = (
        Index("ix_services_sort_order", "sort_order"),
        Index("ix_services_public", "publication_state", "visibility", "sort_order"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)  # sanitised HTML
    icon_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    points: Mapped[list[ServicePoint]] = relationship(
        back_populates="service",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ServicePoint.sort_order",
    )
    technologies: Mapped[list[Technology]] = relationship(secondary="service_technologies")


class ServicePoint(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "service_points"
    __table_args__ = (
        CheckConstraint(in_check("kind", SERVICE_POINT_KINDS), name="ck_service_points_kind"),
        Index("ix_service_points_service_id", "service_id"),
    )

    service_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    service: Mapped[Service] = relationship(back_populates="points")


class ServiceTechnology(Base, TimestampMixin):
    __tablename__ = "service_technologies"

    service_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"), primary_key=True
    )
    technology_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("technologies.id", ondelete="RESTRICT"), primary_key=True
    )
