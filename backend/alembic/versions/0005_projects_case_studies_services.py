"""Projects, case studies and services (with child collections and full-text search)."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005_projects_case_studies"
down_revision: str | None = "0004_auth_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copy of the search document definition (see app/models/projects.py).
PROJECT_SEARCH_SQL = (
    "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(short_description, '')), 'B') || "
    "setweight(to_tsvector('english', coalesce(industry, '')), 'C') || "
    "setweight(to_tsvector('english', "
    "regexp_replace(coalesce(description, ''), '<[^>]*>', ' ', 'g')), 'D')"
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


def _content_columns(table: str) -> list[sa.Column | sa.Constraint]:
    """Slug, workflow state, visibility, publish stamps, SEO and authorship."""
    return [
        sa.Column("slug", sa.String(200), nullable=False),
        sa.Column("publication_state", sa.String(20), server_default="draft", nullable=False),
        sa.Column("visibility", sa.String(20), server_default="private", nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("seo_title", sa.String(255), nullable=True),
        sa.Column("seo_description", sa.Text(), nullable=True),
        sa.Column("og_media_id", postgresql.UUID(as_uuid=True), nullable=True),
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
        sa.ForeignKeyConstraint(["og_media_id"], ["media_assets.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("slug", name=f"uq_{table}_slug"),
    ]


def upgrade() -> None:
    op.create_table(
        "projects",
        _id(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("short_description", sa.String(160), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lifecycle_status", sa.String(40), server_default="planned", nullable=False),
        sa.Column("started_on", sa.Date(), nullable=True),
        sa.Column("completed_on", sa.Date(), nullable=True),
        sa.Column("client_name", sa.String(200), nullable=True),
        sa.Column("client_display_name", sa.String(200), nullable=True),
        sa.Column("show_client", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("industry", sa.String(120), nullable=True),
        sa.Column("live_url", sa.String(2048), nullable=True),
        sa.Column("repo_url", sa.String(2048), nullable=True),
        sa.Column("is_featured", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("cover_media_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("thumbnail_media_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("search", postgresql.TSVECTOR(), sa.Computed(PROJECT_SEARCH_SQL, persisted=True)),
        *_content_columns("projects"),
        *_timestamps(),
        sa.CheckConstraint(
            "lifecycle_status IN ('planned', 'in_progress', 'on_hold', 'completed', "
            "'available_for_collaboration')",
            name="ck_projects_lifecycle_status",
        ),
        sa.CheckConstraint("completed_on >= started_on", name="ck_projects_dates_ordered"),
        sa.CheckConstraint(
            "NOT show_client OR client_display_name IS NOT NULL",
            name="ck_projects_show_client_needs_name",
        ),
        sa.ForeignKeyConstraint(["category_id"], ["project_categories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["cover_media_id"], ["media_assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["thumbnail_media_id"], ["media_assets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_projects_public", "projects", ["publication_state", "visibility", "lifecycle_status"]
    )
    op.create_index(
        "ix_projects_published_at", "projects", ["publication_state", "visibility", "published_at"]
    )
    op.create_index("ix_projects_category_id", "projects", ["category_id"])
    op.create_index("ix_projects_search", "projects", ["search"], postgresql_using="gin")

    op.create_table(
        "project_points",
        _id(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "kind IN ('objective', 'challenge', 'solution', 'feature')",
            name="ck_project_points_kind",
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_project_points_project_id", "project_points", ["project_id"])

    op.create_table(
        "project_technologies",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("technology_id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["technology_id"], ["technologies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("project_id", "technology_id"),
    )

    op.create_table(
        "project_media",
        _id(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("media_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(20), server_default="screenshot", nullable=False),
        sa.Column("caption", sa.String(500), nullable=True),
        sa.Column("alt_text", sa.String(500), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        *_timestamps(),
        sa.CheckConstraint("role IN ('screenshot')", name="ck_project_media_role"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["media_id"], ["media_assets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_project_media_project_id", "project_media", ["project_id"])
    op.create_index("ix_project_media_media_id", "project_media", ["media_id"])

    op.create_table(
        "case_studies",
        _id(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(250), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("problem", sa.Text(), nullable=True),
        sa.Column("challenges", sa.Text(), nullable=True),
        sa.Column("solution", sa.Text(), nullable=True),
        sa.Column("architecture_html", sa.Text(), nullable=True),
        sa.Column("architecture_media_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("process", sa.Text(), nullable=True),
        sa.Column("features", sa.Text(), nullable=True),
        *_content_columns("case_studies"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["architecture_media_id"], ["media_assets.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", name="uq_case_studies_project_id"),
    )
    op.create_index(
        "ix_case_studies_public",
        "case_studies",
        ["publication_state", "visibility", "published_at"],
    )

    op.create_table(
        "case_study_results",
        _id(),
        sa.Column("case_study_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("value_text", sa.String(200), nullable=False),
        sa.Column("evidence_note", sa.Text(), nullable=False),
        sa.Column("verified_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("client_approved", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "length(trim(evidence_note)) > 0", name="ck_case_study_results_evidence_present"
        ),
        sa.ForeignKeyConstraint(["case_study_id"], ["case_studies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["verified_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_case_study_results_case_study_id", "case_study_results", ["case_study_id"])

    op.create_table(
        "case_study_media",
        _id(),
        sa.Column("case_study_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("media_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(20), server_default="screenshot", nullable=False),
        sa.Column("caption", sa.String(500), nullable=True),
        sa.Column("alt_text", sa.String(500), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "kind IN ('screenshot', 'architecture')", name="ck_case_study_media_kind"
        ),
        sa.ForeignKeyConstraint(["case_study_id"], ["case_studies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["media_id"], ["media_assets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_case_study_media_case_study_id", "case_study_media", ["case_study_id"])
    op.create_index("ix_case_study_media_media_id", "case_study_media", ["media_id"])

    op.create_table(
        "case_study_related_projects",
        sa.Column("case_study_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["case_study_id"], ["case_studies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("case_study_id", "project_id"),
    )

    op.create_table(
        "services",
        _id(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("icon_key", sa.String(120), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        *_content_columns("services"),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_services_sort_order", "services", ["sort_order"])
    op.create_index(
        "ix_services_public", "services", ["publication_state", "visibility", "sort_order"]
    )

    op.create_table(
        "service_points",
        _id(),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "kind IN ('problem', 'included', 'process_step')", name="ck_service_points_kind"
        ),
        sa.ForeignKeyConstraint(["service_id"], ["services.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_service_points_service_id", "service_points", ["service_id"])

    op.create_table(
        "service_technologies",
        sa.Column("service_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("technology_id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["service_id"], ["services.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["technology_id"], ["technologies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("service_id", "technology_id"),
    )


def downgrade() -> None:
    op.drop_table("service_technologies")
    op.drop_index("ix_service_points_service_id", table_name="service_points")
    op.drop_table("service_points")
    op.drop_index("ix_services_public", table_name="services")
    op.drop_index("ix_services_sort_order", table_name="services")
    op.drop_table("services")
    op.drop_table("case_study_related_projects")
    op.drop_index("ix_case_study_media_media_id", table_name="case_study_media")
    op.drop_index("ix_case_study_media_case_study_id", table_name="case_study_media")
    op.drop_table("case_study_media")
    op.drop_index("ix_case_study_results_case_study_id", table_name="case_study_results")
    op.drop_table("case_study_results")
    op.drop_index("ix_case_studies_public", table_name="case_studies")
    op.drop_table("case_studies")
    op.drop_index("ix_project_media_media_id", table_name="project_media")
    op.drop_index("ix_project_media_project_id", table_name="project_media")
    op.drop_table("project_media")
    op.drop_table("project_technologies")
    op.drop_index("ix_project_points_project_id", table_name="project_points")
    op.drop_table("project_points")
    op.drop_index("ix_projects_search", table_name="projects")
    op.drop_index("ix_projects_category_id", table_name="projects")
    op.drop_index("ix_projects_published_at", table_name="projects")
    op.drop_index("ix_projects_public", table_name="projects")
    op.drop_table("projects")
