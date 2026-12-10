"""Blog posts, categories and tags (plan §3.3)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import CheckConstraint, Computed, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.db.mixins import ContentMixin, UUIDPrimaryKeyMixin
from app.db.types import SEARCH_TYPE

# Weighted full-text document: title (A) > excerpt (B) > body text (D), tags stripped.
BLOG_SEARCH_SQL = (
    "setweight(to_tsvector('english', coalesce(title, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(excerpt, '')), 'B') || "
    "setweight(to_tsvector('english', "
    "regexp_replace(coalesce(body, ''), '<[^>]*>', ' ', 'g')), 'D')"
)


class BlogCategory(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "blog_categories"

    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(140), unique=True, nullable=False)


class Tag(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "tags"

    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)


class BlogPost(Base, UUIDPrimaryKeyMixin, TimestampMixin, ContentMixin):
    __tablename__ = "blog_posts"
    __table_args__ = (
        CheckConstraint(
            "reading_minutes IS NULL OR reading_minutes > 0",
            name="ck_blog_posts_reading_minutes_positive",
        ),
        Index("ix_blog_posts_public", "publication_state", "visibility", "published_at"),
        Index("ix_blog_posts_category_id", "category_id"),
        Index("ix_blog_posts_author_id", "author_id"),
        Index("ix_blog_posts_search", "search", postgresql_using="gin"),
    )

    title: Mapped[str] = mapped_column(String(250), nullable=False)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)  # sanitised HTML
    cover_media_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=True
    )
    # RESTRICT: a user who wrote posts is disabled, never deleted.
    author_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    category_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("blog_categories.id", ondelete="RESTRICT"), nullable=True
    )
    reading_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    search: Mapped[str | None] = mapped_column(
        SEARCH_TYPE, Computed(BLOG_SEARCH_SQL, persisted=True), nullable=True
    )

    category: Mapped[BlogCategory | None] = relationship()
    tags: Mapped[list[Tag]] = relationship(secondary="post_tags")


class PostTag(Base, TimestampMixin):
    __tablename__ = "post_tags"
    __table_args__ = (Index("ix_post_tags_tag_id", "tag_id"),)

    post_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("blog_posts.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )
