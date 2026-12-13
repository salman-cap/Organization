"""Response models for the admin, auth and operations endpoints (plan BE-10 follow-up).

They exist so the OpenAPI document describes every response field, which is what the generated
frontend types and the breaking-change check are built from. FastAPI validates each response
against its model, so a payload that drifts from its model fails the tests.

Admin item models are generated from the SQLAlchemy columns (the same columns
``admin_columns`` serialises), plus the nested collections each service adds, so a new column
cannot be forgotten.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, create_model
from sqlalchemy import inspect as sa_inspect

from app.models import (
    BlogCategory,
    BlogPost,
    CaseStudy,
    MediaAsset,
    Product,
    Project,
    ProjectCategory,
    Service,
    Tag,
    TeamMember,
    Technology,
    Testimonial,
    Update,
)
from app.schemas.common import DataResponse, ListResponse

HIDDEN_COLUMNS = frozenset({"search"})  # keep in step with content_common.HIDDEN_COLUMNS


def _python_type(column: Any) -> Any:
    try:
        python_type = column.type.python_type
    except NotImplementedError:
        return Any
    if python_type is UUID:
        return str  # serialised with jsonable_encoder
    if python_type is Decimal:
        return float
    if python_type in (str, int, bool, float, datetime, date):
        return python_type
    return Any


def column_model(name: str, model: Any, extras: dict[str, Any] | None = None) -> type[BaseModel]:
    """A response model with one field per mapped column (nullable columns allow ``None``)."""
    fields: dict[str, Any] = {}
    for attr in sa_inspect(model).column_attrs:
        if attr.key in HIDDEN_COLUMNS:
            continue
        column = attr.columns[0]
        python_type = _python_type(column)
        fields[attr.key] = (python_type | None if column.nullable else python_type, ...)
    for key, annotation in (extras or {}).items():
        fields[key] = (annotation, ...)
    return create_model(name, __config__=ConfigDict(extra="ignore"), **fields)


# ---- nested pieces ---------------------------------------------------------------------------


class TechnologyRef(BaseModel):
    id: str
    name: str
    slug: str
    technology_group: str
    icon_key: str | None


class PointOut(BaseModel):
    kind: str
    body: str


class CategoryRef(BaseModel):
    id: str
    name: str


class ProjectMediaOut(BaseModel):
    media_id: str
    kind: str
    caption: str | None
    alt_text: str | None


class CaseStudyResultOut(BaseModel):
    id: str
    label: str
    value_text: str
    evidence_note: str | None
    verified_by: str | None
    verified_at: str | None
    client_approved: bool


class ProductFeatureOut(BaseModel):
    title: str
    description: str | None


class ProductMediaOut(BaseModel):
    media_id: str
    caption: str | None
    alt_text: str | None


class TagRef(BaseModel):
    id: str
    name: str
    slug: str


class MilestoneOut(BaseModel):
    id: str
    title: str
    state: str
    is_public: bool


# ---- admin items -----------------------------------------------------------------------------

ServiceAdmin = column_model(
    "ServiceAdmin", Service, {"points": list[PointOut], "technologies": list[TechnologyRef]}
)
ProjectAdmin = column_model(
    "ProjectAdmin",
    Project,
    {
        "category": CategoryRef,
        "points": list[PointOut],
        "technologies": list[TechnologyRef],
        "media": list[ProjectMediaOut],
    },
)
CaseStudyAdmin = column_model(
    "CaseStudyAdmin",
    CaseStudy,
    {
        "results": list[CaseStudyResultOut],
        "media": list[ProjectMediaOut],
        "related_project_ids": list[str],
    },
)
ProductAdmin = column_model(
    "ProductAdmin",
    Product,
    {
        "features": list[ProductFeatureOut],
        "technologies": list[TechnologyRef],
        "media": list[ProductMediaOut],
    },
)
UpdateAdmin = column_model("UpdateAdmin", Update)
BlogPostAdmin = column_model("BlogPostAdmin", BlogPost, {"tags": list[TagRef]})
TestimonialAdmin = column_model("TestimonialAdmin", Testimonial)
TeamMemberAdmin = column_model("TeamMemberAdmin", TeamMember)
TechnologyAdmin = column_model("TechnologyAdmin", Technology)
ProjectCategoryAdmin = column_model("ProjectCategoryAdmin", ProjectCategory)
BlogCategoryAdmin = column_model("BlogCategoryAdmin", BlogCategory)
TagAdmin = column_model("TagAdmin", Tag)
MediaColumns = column_model("MediaColumns", MediaAsset)  # documents which columns exist


class MediaAdmin(BaseModel):
    id: str
    url: str
    variants: dict[str, str]
    original_filename: str
    mime_type: str
    size_bytes: int
    width: int | None
    height: int | None
    alt_text: str | None
    kind: str
    sha256: str | None
    created_at: str | None
    usage_count: int | None = None


class PreviewToken(BaseModel):
    token: str
    expires_in: int


# ---- users and sessions ----------------------------------------------------------------------


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    is_active: bool
    roles: list[str]
    permissions: list[str]
    must_change_password: bool


class UserEnvelope(BaseModel):
    user: UserOut


class ActionLink(BaseModel):
    """Only present when no mail transport is configured (shown to the Super Admin)."""

    user: UserOut | None = None
    action_link: str | None = None
    status: str | None = None


class StatusMessage(BaseModel):
    status: str


# ---- inquiries -------------------------------------------------------------------------------


class InquirySummary(BaseModel):
    id: str
    reference_code: str
    full_name: str
    email: str
    company: str | None
    project_type: str
    status: str
    assigned_to: str | None
    attachment_count: int
    created_at: datetime


class InquiryNoteOut(BaseModel):
    id: str
    body: str
    author_id: str
    author_name: str | None
    created_at: datetime


class InquiryHistoryOut(BaseModel):
    from_status: str | None
    to_status: str
    changed_by: str | None
    changed_by_name: str | None
    changed_at: datetime


class InquiryAttachmentOut(BaseModel):
    id: str
    original_name: str
    mime_type: str
    size_bytes: int
    scan_status: str
    created_at: datetime


class InquiryDetail(InquirySummary):
    phone: str | None
    budget_range: str | None
    description: str
    preferred_contact: str
    consent_at: datetime
    source_page: str | None
    spam_score: float | None
    notes: list[InquiryNoteOut]
    status_history: list[InquiryHistoryOut]
    attachments: list[InquiryAttachmentOut]


class InquiryReceipt(BaseModel):
    reference_code: str


class FormToken(BaseModel):
    form_token: str


# ---- dashboard, settings, audit --------------------------------------------------------------


class DashboardSummary(BaseModel):
    total_projects: int
    completed_projects: int
    active_projects: int
    published_products: int
    new_inquiries: int | None
    pending_inquiries: int | None


class PipelineStage(BaseModel):
    status: str
    count: int


class MonthCount(BaseModel):
    month: str
    count: int


class ActivityEntry(BaseModel):
    action: str
    entity_type: str
    entity_id: str | None
    actor_name: str | None
    created_at: datetime


class SettingOut(BaseModel):
    key: str
    value: dict[str, Any]
    updated_at: datetime | None
    updated_by: str | None


class AuditActor(BaseModel):
    id: str
    full_name: str | None
    email: str | None


class AuditEntry(BaseModel):
    id: str
    created_at: datetime
    actor: AuditActor | None
    action: str
    entity_type: str
    entity_id: str | None
    metadata: dict[str, Any] | None
    ip: str | None
    user_agent: str | None


class HealthStatus(BaseModel):
    status: str


class ReadyStatus(BaseModel):
    status: str
    checks: dict[str, str]


# ---- envelopes -------------------------------------------------------------------------------


def one(model: Any) -> Any:
    """``{"data": model}`` for ``response_model=``."""
    return DataResponse[model]


def many(model: Any) -> Any:
    """``{"data": [model, ...]}`` for unpaginated collections."""
    return DataResponse[list[model]]


def page(model: Any) -> Any:
    """``{"data": [...], "meta": {...}}`` for paginated lists."""
    return ListResponse[model]
