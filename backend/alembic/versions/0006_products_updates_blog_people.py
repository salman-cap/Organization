"""Products, updates, milestones, blog, testimonials and team members."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006_products_updates_blog"
down_revision: str | None = "0005_projects_case_studies"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copy of the search document definition (see app/models/blog.py).
BLOG_SEARCH_SQL = (
    "setweight(to_tsvector('english', coalesce(title, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(excerpt, '')), 'B') || "
    "setweight(to_tsvector('english', "
    "regexp_replace(coalesce(body, ''), '<[^>]*>', ' ', 'g')), 'D')"
)


def _id() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        server_default=sa.text("gen_random_uuid()"),
        nullable=False,
    )


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def _publication_columns(table: str) -> list[sa.Column | sa.Constraint]:
    """Workflow state, visibility, publish stamps and authorship (no slug / SEO)."""
    return [
        sa.Column("publication_state", sa.String(20), server_default="draft", nullable=False),
        sa.Column("visibility", sa.String(20), server_default="private", nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(
            "publication_state IN ('draft', 'in_review', 'published', 'archived')",
            name=f"ck_{table}_publication_state",
        ),
        sa.CheckConstraint(
            "publication_state <> 'published' OR published_at IS NOT NULL",
            name=f"ck_{table}_published_has_timestamp",
        ),
        sa.CheckConstraint("visibility IN ('public', 'private')", name=f"ck_{table}_visibility"),
        sa.ForeignKeyConstraint(["published_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
    ]


def _content_columns(table: str) -> list[sa.Column | sa.Constraint]:
    """Slug and SEO fields on top of the publication columns."""
    return [
        sa.Column("slug", sa.String(200), nullable=False),
        sa.Column("seo_title", sa.String(255), nullable=True),
        sa.Column("seo_description", sa.Text(), nullable=True),
        sa.Column("og_media_id", postgresql.UUID(as_uuid=True), nullable=True),
        *_publication_columns(table),
        sa.ForeignKeyConstraint(["og_media_id"], ["media_assets.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("slug", name=f"uq_{table}_slug"),
    ]


def upgrade() -> None:
    op.create_table(
        "products",
        _id(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("tagline", sa.String(300), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category", sa.String(120), nullable=True),
        sa.Column("status", sa.String(30), server_default="in_development", nullable=False),
        sa.Column("release_date", sa.Date(), nullable=True),
        sa.Column("website_url", sa.String(2048), nullable=True),
        sa.Column("docs_url", sa.String(2048), nullable=True),
        sa.Column("logo_media_id", postgresql.UUID(as_uuid=True), nullable=True),
        *_content_columns("products"),
        *_timestamps(),
        sa.CheckConstraint(
            "status IN ('in_development', 'beta', 'released', 'maintenance', 'discontinued')",
            name="ck_products_status",
        ),
        sa.ForeignKeyConstraint(["logo_media_id"], ["media_assets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_products_public", "products", ["publication_state", "visibility", "status"])

    op.create_table(
        "product_features",
        _id(),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_product_features_product_id", "product_features", ["product_id"])

    op.create_table(
        "product_media",
        _id(),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("media_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("caption", sa.String(500), nullable=True),
        sa.Column("alt_text", sa.String(500), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["media_id"], ["media_assets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_product_media_product_id", "product_media", ["product_id"])
    op.create_index("ix_product_media_media_id", "product_media", ["media_id"])

    op.create_table(
        "product_technologies",
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("technology_id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["technology_id"], ["technologies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("product_id", "technology_id"),
    )

    op.create_table(
        "updates",
        _id(),
        sa.Column("title", sa.String(250), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("cover_media_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=True),
        *_content_columns("updates"),
        *_timestamps(),
        sa.CheckConstraint(
            "category IN ('project_update', 'product_announcement', 'company_news', "
            "'milestone', 'new_service')",
            name="ck_updates_category",
        ),
        sa.ForeignKeyConstraint(["cover_media_id"], ["media_assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_updates_public", "updates", ["publication_state", "visibility", "published_at"]
    )
    op.create_index("ix_updates_category", "updates", ["category"])
    op.create_index("ix_updates_project_id", "updates", ["project_id"])
    op.create_index("ix_updates_product_id", "updates", ["product_id"])

    op.create_table(
        "milestones",
        _id(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(250), nullable=False),
        sa.Column("state", sa.String(20), server_default="planned", nullable=False),
        sa.Column("is_public", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        *_timestamps(),
        sa.CheckConstraint("state IN ('completed', 'next', 'planned')", name="ck_milestones_state"),
        sa.CheckConstraint(
            "(project_id IS NULL) <> (product_id IS NULL)", name="ck_milestones_single_owner"
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_milestones_project_id", "milestones", ["project_id"])
    op.create_index("ix_milestones_product_id", "milestones", ["product_id"])

    op.create_table(
        "blog_categories",
        _id(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(140), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_blog_categories_name"),
        sa.UniqueConstraint("slug", name="uq_blog_categories_slug"),
    )
    op.create_table(
        "tags",
        _id(),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_tags_name"),
        sa.UniqueConstraint("slug", name="uq_tags_slug"),
    )

    op.create_table(
        "blog_posts",
        _id(),
        sa.Column("title", sa.String(250), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("cover_media_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reading_minutes", sa.Integer(), nullable=True),
        sa.Column("search", postgresql.TSVECTOR(), sa.Computed(BLOG_SEARCH_SQL, persisted=True)),
        *_content_columns("blog_posts"),
        *_timestamps(),
        sa.CheckConstraint(
            "reading_minutes IS NULL OR reading_minutes > 0",
            name="ck_blog_posts_reading_minutes_positive",
        ),
        sa.ForeignKeyConstraint(["cover_media_id"], ["media_assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["category_id"], ["blog_categories.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_blog_posts_public", "blog_posts", ["publication_state", "visibility", "published_at"]
    )
    op.create_index("ix_blog_posts_category_id", "blog_posts", ["category_id"])
    op.create_index("ix_blog_posts_author_id", "blog_posts", ["author_id"])
    op.create_index("ix_blog_posts_search", "blog_posts", ["search"], postgresql_using="gin")

    op.create_table(
        "post_tags",
        sa.Column("post_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tag_id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["post_id"], ["blog_posts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tag_id"], ["tags.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("post_id", "tag_id"),
    )
    op.create_index("ix_post_tags_tag_id", "post_tags", ["tag_id"])

    op.create_table(
        "testimonials",
        _id(),
        sa.Column("author_name", sa.String(200), nullable=False),
        sa.Column("author_role", sa.String(200), nullable=True),
        sa.Column("company", sa.String(200), nullable=True),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_approved", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consent_note", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        *_publication_columns("testimonials"),
        *_timestamps(),
        sa.CheckConstraint(
            "NOT is_approved OR (approved_at IS NOT NULL "
            "AND consent_note IS NOT NULL AND length(trim(consent_note)) > 0)",
            name="ck_testimonials_approval_needs_consent",
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_testimonials_public",
        "testimonials",
        ["publication_state", "visibility", "is_approved"],
    )
    op.create_index("ix_testimonials_project_id", "testimonials", ["project_id"])

    op.create_table(
        "team_members",
        _id(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("role_title", sa.String(200), nullable=False),
        sa.Column("bio", sa.Text(), nullable=True),
        sa.Column("photo_media_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_published", sa.Boolean(), server_default=sa.false(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["photo_media_id"], ["media_assets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_team_members_public", "team_members", ["is_published", "sort_order"])


def downgrade() -> None:
    op.drop_index("ix_team_members_public", table_name="team_members")
    op.drop_table("team_members")
    op.drop_index("ix_testimonials_project_id", table_name="testimonials")
    op.drop_index("ix_testimonials_public", table_name="testimonials")
    op.drop_table("testimonials")
    op.drop_index("ix_post_tags_tag_id", table_name="post_tags")
    op.drop_table("post_tags")
    op.drop_index("ix_blog_posts_search", table_name="blog_posts")
    op.drop_index("ix_blog_posts_author_id", table_name="blog_posts")
    op.drop_index("ix_blog_posts_category_id", table_name="blog_posts")
    op.drop_index("ix_blog_posts_public", table_name="blog_posts")
    op.drop_table("blog_posts")
    op.drop_table("tags")
    op.drop_table("blog_categories")
    op.drop_index("ix_milestones_product_id", table_name="milestones")
    op.drop_index("ix_milestones_project_id", table_name="milestones")
    op.drop_table("milestones")
    op.drop_index("ix_updates_product_id", table_name="updates")
    op.drop_index("ix_updates_project_id", table_name="updates")
    op.drop_index("ix_updates_category", table_name="updates")
    op.drop_index("ix_updates_public", table_name="updates")
    op.drop_table("updates")
    op.drop_table("product_technologies")
    op.drop_index("ix_product_media_media_id", table_name="product_media")
    op.drop_index("ix_product_media_product_id", table_name="product_media")
    op.drop_table("product_media")
    op.drop_index("ix_product_features_product_id", table_name="product_features")
    op.drop_table("product_features")
    op.drop_index("ix_products_public", table_name="products")
    op.drop_table("products")
