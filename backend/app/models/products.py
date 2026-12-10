"""Products, their features and media (plan §3.3)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import PRODUCT_STATUSES
from app.db.base import Base, TimestampMixin
from app.db.mixins import ContentMixin, UUIDPrimaryKeyMixin, in_check
from app.models.taxonomy import Technology


class Product(Base, UUIDPrimaryKeyMixin, TimestampMixin, ContentMixin):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(in_check("status", PRODUCT_STATUSES), name="ck_products_status"),
        Index("ix_products_public", "publication_state", "visibility", "status"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    tagline: Mapped[str | None] = mapped_column(String(300), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)  # sanitised HTML
    category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="in_development", server_default="in_development", nullable=False
    )
    release_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    website_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    docs_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    logo_media_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=True
    )

    features: Mapped[list[ProductFeature]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ProductFeature.sort_order",
    )
    media: Mapped[list[ProductMedia]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ProductMedia.sort_order",
    )
    technologies: Mapped[list[Technology]] = relationship(secondary="product_technologies")


class ProductFeature(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "product_features"
    __table_args__ = (Index("ix_product_features_product_id", "product_id"),)

    product_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    product: Mapped[Product] = relationship(back_populates="features")


class ProductMedia(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "product_media"
    __table_args__ = (
        Index("ix_product_media_product_id", "product_id"),
        Index("ix_product_media_media_id", "media_id"),
    )

    product_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    media_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=False
    )
    caption: Mapped[str | None] = mapped_column(String(500), nullable=True)
    alt_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    product: Mapped[Product] = relationship(back_populates="media")


class ProductTechnology(Base, TimestampMixin):
    __tablename__ = "product_technologies"

    product_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    technology_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("technologies.id", ondelete="RESTRICT"), primary_key=True
    )
