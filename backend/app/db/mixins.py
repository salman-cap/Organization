"""Reusable column sets for SQLAlchemy models (plan §3.1).

Enums are stored as VARCHAR + CHECK (decision D5) so status sets can change with a plain
migration. Constraint names include the table name so they stay unique and predictable.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, declared_attr, mapped_column
from sqlalchemy.schema import FetchedValue

from app.core.constants import (
    DEFAULT_PUBLICATION_STATE,
    DEFAULT_VISIBILITY,
    PUBLICATION_STATES,
    VISIBILITIES,
)
from app.db.base import TimestampMixin

__all__ = ["ContentMixin", "TimestampMixin", "UUIDPrimaryKeyMixin", "in_check"]


def in_check(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


class UUIDPrimaryKeyMixin:
    """UUID primary key; the database default (``gen_random_uuid()``) is set in migrations."""

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4, server_default=FetchedValue()
    )


class ContentMixin:
    """Columns shared by every publishable content table.

    Public exposure requires ``publication_state = 'published' AND visibility = 'public'
    AND published_at <= now()`` (plan §3.4); that predicate lives in one repository helper.
    """

    @declared_attr
    def slug(cls) -> Mapped[str]:
        return mapped_column(String(200), unique=True, nullable=False)

    @declared_attr
    def publication_state(cls) -> Mapped[str]:
        return mapped_column(
            String(20),
            CheckConstraint(
                in_check("publication_state", PUBLICATION_STATES),
                name=f"ck_{cls.__tablename__}_publication_state",  # type: ignore[attr-defined]
            ),
            nullable=False,
            default=DEFAULT_PUBLICATION_STATE,
            server_default=DEFAULT_PUBLICATION_STATE,
        )

    @declared_attr
    def visibility(cls) -> Mapped[str]:
        return mapped_column(
            String(20),
            CheckConstraint(
                in_check("visibility", VISIBILITIES),
                name=f"ck_{cls.__tablename__}_visibility",  # type: ignore[attr-defined]
            ),
            nullable=False,
            default=DEFAULT_VISIBILITY,
            server_default=DEFAULT_VISIBILITY,
        )

    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @declared_attr
    def published_by(cls) -> Mapped[UUID | None]:
        return mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    seo_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    seo_description: Mapped[str | None] = mapped_column(Text, nullable=True)

    @declared_attr
    def og_media_id(cls) -> Mapped[UUID | None]:
        # RESTRICT: media in use cannot be deleted (plan §3.1).
        return mapped_column(ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=True)

    @declared_attr
    def created_by(cls) -> Mapped[UUID | None]:
        return mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    @declared_attr
    def updated_by(cls) -> Mapped[UUID | None]:
        return mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
