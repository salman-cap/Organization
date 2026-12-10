"""Projects, their child collections, and case studies (plan §3.3)."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import (
    CASE_STUDY_MEDIA_KINDS,
    PROJECT_LIFECYCLE_STATUSES,
    PROJECT_MEDIA_ROLES,
    PROJECT_POINT_KINDS,
)
from app.db.base import Base, TimestampMixin
from app.db.mixins import ContentMixin, UUIDPrimaryKeyMixin, in_check
from app.db.types import SEARCH_TYPE
from app.models.taxonomy import ProjectCategory, Technology

# Weighted full-text document: name (A) > summary (B) > industry (C) > body text (D).
# The HTML body is stripped of tags so markup never matches a search.
PROJECT_SEARCH_SQL = (
    "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(short_description, '')), 'B') || "
    "setweight(to_tsvector('english', coalesce(industry, '')), 'C') || "
    "setweight(to_tsvector('english', "
    "regexp_replace(coalesce(description, ''), '<[^>]*>', ' ', 'g')), 'D')"
)


class Project(Base, UUIDPrimaryKeyMixin, TimestampMixin, ContentMixin):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            in_check("lifecycle_status", PROJECT_LIFECYCLE_STATUSES),
            name="ck_projects_lifecycle_status",
        ),
        CheckConstraint("completed_on >= started_on", name="ck_projects_dates_ordered"),
        # A client may only be named publicly once a display name has been chosen.
        CheckConstraint(
            "NOT show_client OR client_display_name IS NOT NULL",
            name="ck_projects_show_client_needs_name",
        ),
        Index("ix_projects_public", "publication_state", "visibility", "lifecycle_status"),
        Index("ix_projects_published_at", "publication_state", "visibility", "published_at"),
        Index("ix_projects_category_id", "category_id"),
        Index("ix_projects_search", "search", postgresql_using="gin"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    short_description: Mapped[str | None] = mapped_column(String(160), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)  # sanitised HTML
    category_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("project_categories.id", ondelete="RESTRICT"), nullable=False
    )
    lifecycle_status: Mapped[str] = mapped_column(
        String(40), default="planned", server_default="planned", nullable=False
    )
    started_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # INTERNAL: never part of any public schema.
    client_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    client_display_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    show_client: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    industry: Mapped[str | None] = mapped_column(String(120), nullable=True)
    live_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    repo_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    is_featured: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    cover_media_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=True
    )
    thumbnail_media_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=True
    )
    search: Mapped[str | None] = mapped_column(
        SEARCH_TYPE, Computed(PROJECT_SEARCH_SQL, persisted=True), nullable=True
    )

    category: Mapped[ProjectCategory] = relationship()
    points: Mapped[list[ProjectPoint]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ProjectPoint.sort_order",
    )
    technologies: Mapped[list[Technology]] = relationship(secondary="project_technologies")
    media: Mapped[list[ProjectMedia]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ProjectMedia.sort_order",
    )
    case_study: Mapped[CaseStudy | None] = relationship(back_populates="project", uselist=False)


class ProjectPoint(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "project_points"
    __table_args__ = (
        CheckConstraint(in_check("kind", PROJECT_POINT_KINDS), name="ck_project_points_kind"),
        Index("ix_project_points_project_id", "project_id"),
    )

    project_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    project: Mapped[Project] = relationship(back_populates="points")


class ProjectTechnology(Base, TimestampMixin):
    __tablename__ = "project_technologies"

    project_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    technology_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("technologies.id", ondelete="RESTRICT"), primary_key=True
    )


class ProjectMedia(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "project_media"
    __table_args__ = (
        CheckConstraint(in_check("role", PROJECT_MEDIA_ROLES), name="ck_project_media_role"),
        Index("ix_project_media_project_id", "project_id"),
        Index("ix_project_media_media_id", "media_id"),
    )

    project_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    media_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[str] = mapped_column(
        String(20), default="screenshot", server_default="screenshot", nullable=False
    )
    caption: Mapped[str | None] = mapped_column(String(500), nullable=True)
    alt_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    project: Mapped[Project] = relationship(back_populates="media")


class CaseStudy(Base, UUIDPrimaryKeyMixin, TimestampMixin, ContentMixin):
    __tablename__ = "case_studies"
    __table_args__ = (
        Index("ix_case_studies_public", "publication_state", "visibility", "published_at"),
    )

    # One case study per project; SET NULL keeps the write-up if the project is removed.
    project_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        unique=True,
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Sanitised HTML sections.
    problem: Mapped[str | None] = mapped_column(Text, nullable=True)
    challenges: Mapped[str | None] = mapped_column(Text, nullable=True)
    solution: Mapped[str | None] = mapped_column(Text, nullable=True)
    architecture_html: Mapped[str | None] = mapped_column(Text, nullable=True)
    architecture_media_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=True
    )
    process: Mapped[str | None] = mapped_column(Text, nullable=True)
    features: Mapped[str | None] = mapped_column(Text, nullable=True)

    project: Mapped[Project | None] = relationship(back_populates="case_study")
    results: Mapped[list[CaseStudyResult]] = relationship(
        back_populates="case_study",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CaseStudyResult.sort_order",
    )
    media: Mapped[list[CaseStudyMedia]] = relationship(
        back_populates="case_study",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CaseStudyMedia.sort_order",
    )
    related_projects: Mapped[list[Project]] = relationship(secondary="case_study_related_projects")


class CaseStudyResult(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A measured outcome. Public only once verified AND approved by the client (plan §3.3)."""

    __tablename__ = "case_study_results"
    __table_args__ = (
        CheckConstraint(
            "length(trim(evidence_note)) > 0", name="ck_case_study_results_evidence_present"
        ),
        Index("ix_case_study_results_case_study_id", "case_study_id"),
    )

    case_study_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("case_studies.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    value_text: Mapped[str] = mapped_column(String(200), nullable=False)
    evidence_note: Mapped[str] = mapped_column(Text, nullable=False)
    verified_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    client_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    case_study: Mapped[CaseStudy] = relationship(back_populates="results")


class CaseStudyMedia(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "case_study_media"
    __table_args__ = (
        CheckConstraint(in_check("kind", CASE_STUDY_MEDIA_KINDS), name="ck_case_study_media_kind"),
        Index("ix_case_study_media_case_study_id", "case_study_id"),
        Index("ix_case_study_media_media_id", "media_id"),
    )

    case_study_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("case_studies.id", ondelete="CASCADE"), nullable=False
    )
    media_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=False
    )
    kind: Mapped[str] = mapped_column(
        String(20), default="screenshot", server_default="screenshot", nullable=False
    )
    caption: Mapped[str | None] = mapped_column(String(500), nullable=True)
    alt_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    case_study: Mapped[CaseStudy] = relationship(back_populates="media")


class CaseStudyRelatedProject(Base, TimestampMixin):
    __tablename__ = "case_study_related_projects"

    case_study_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("case_studies.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
