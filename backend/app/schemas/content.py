"""Request and response schemas for the core content API (plan §4).

Public (``Public*``) and admin shapes are separate classes on purpose: a public response model
can only ever contain the fields it declares, so an internal column added to a table later
cannot leak by accident.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.core.constants import (
    CASE_STUDY_MEDIA_KINDS,
    PROJECT_LIFECYCLE_STATUSES,
    PROJECT_MEDIA_ROLES,
    PROJECT_POINT_KINDS,
    SERVICE_POINT_KINDS,
    VISIBILITIES,
)
from app.core.html_sanitizer import sanitize_html

TECHNOLOGY_GROUPS = ("frontend", "backend", "mobile", "database", "devops", "cloud", "ai")


def _pattern(values: tuple[str, ...]) -> str:
    return "^(" + "|".join(values) + ")$"


def _clean_html(value: str | None) -> str | None:
    return sanitize_html(value)


def _http_url(value: str | None) -> str | None:
    if value is not None and not value.lower().startswith(("http://", "https://")):
        raise ValueError("must start with http:// or https://")
    return value


Html = Annotated[str | None, AfterValidator(_clean_html)]
HttpUrl = Annotated[str | None, Field(max_length=2048), AfterValidator(_http_url)]
Slug = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---- Public output ---------------------------------------------------------------------------


class MediaOut(BaseModel):
    id: str
    url: str
    variants: dict[str, str]
    mime_type: str
    width: int | None
    height: int | None
    alt_text: str | None


class TechnologyOut(BaseModel):
    id: str
    name: str
    slug: str
    technology_group: str
    icon_key: str | None


class CategoryOut(BaseModel):
    id: str
    name: str
    slug: str


class PointOut(BaseModel):
    kind: str
    body: str


class MediaItemOut(BaseModel):
    media: MediaOut
    kind: str
    caption: str | None
    alt_text: str | None


class SeoOut(BaseModel):
    title: str | None
    description: str | None
    og_image: MediaOut | None


class ProjectRef(BaseModel):
    slug: str
    name: str
    short_description: str | None
    thumbnail: MediaOut | None


class CaseStudyRef(BaseModel):
    slug: str
    title: str
    summary: str | None


class PublicServiceSummary(BaseModel):
    slug: str
    name: str
    summary: str | None
    icon_key: str | None


class PublicService(PublicServiceSummary):
    description: str | None
    points: list[PointOut]
    technologies: list[TechnologyOut]
    seo: SeoOut


class PublicProjectSummary(BaseModel):
    slug: str
    name: str
    short_description: str | None
    category: CategoryOut
    lifecycle_status: str
    started_on: date | None
    completed_on: date | None
    industry: str | None
    client: str | None  # the approved display name only, never the internal client name
    is_featured: bool
    published_at: datetime | None  # None only in draft previews
    technologies: list[TechnologyOut]
    cover: MediaOut | None
    thumbnail: MediaOut | None


class PublicProject(PublicProjectSummary):
    description: str | None
    points: list[PointOut]
    media: list[MediaItemOut]
    live_url: str | None
    repo_url: str | None
    case_study: CaseStudyRef | None
    seo: SeoOut


class PublicResult(BaseModel):
    label: str
    value_text: str


class PublicCaseStudySummary(BaseModel):
    slug: str
    title: str
    summary: str | None
    published_at: datetime | None  # None only in draft previews
    project: ProjectRef | None


class PublicCaseStudy(PublicCaseStudySummary):
    problem: str | None
    challenges: str | None
    solution: str | None
    architecture_html: str | None
    architecture_media: MediaOut | None
    process: str | None
    features: str | None
    results: list[PublicResult]
    media: list[MediaItemOut]
    related_projects: list[ProjectRef]
    seo: SeoOut


class PublicCategoryCount(CategoryOut):
    project_count: int


class PublicTechnologyGroup(BaseModel):
    group: str
    technologies: list[TechnologyOut]


# ---- Admin input -----------------------------------------------------------------------------


class ContentPatch(Strict):
    """Fields every publishable item shares. ``publication_state`` is never settable here."""

    slug: Slug | None = None
    visibility: str | None = Field(default=None, pattern=_pattern(VISIBILITIES))
    seo_title: str | None = Field(default=None, max_length=255)
    seo_description: str | None = Field(default=None, max_length=1000)
    og_media_id: UUID | None = None


class ServicePatch(ContentPatch):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = Field(default=None, max_length=2000)
    description: Html = None
    icon_key: str | None = Field(default=None, max_length=120)
    sort_order: int | None = Field(default=None, ge=0)


class ServiceCreate(ServicePatch):
    name: str = Field(min_length=1, max_length=200)


class ProjectPatch(ContentPatch):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    short_description: str | None = Field(default=None, max_length=160)
    description: Html = None
    category_id: UUID | None = None
    lifecycle_status: str | None = Field(default=None, pattern=_pattern(PROJECT_LIFECYCLE_STATUSES))
    started_on: date | None = None
    completed_on: date | None = None
    client_name: str | None = Field(default=None, max_length=200)
    client_display_name: str | None = Field(default=None, max_length=200)
    show_client: bool | None = None
    industry: str | None = Field(default=None, max_length=120)
    live_url: HttpUrl = None
    repo_url: HttpUrl = None
    is_featured: bool | None = None
    cover_media_id: UUID | None = None
    thumbnail_media_id: UUID | None = None


class ProjectCreate(ProjectPatch):
    name: str = Field(min_length=1, max_length=200)
    category_id: UUID


class CaseStudyPatch(ContentPatch):
    title: str | None = Field(default=None, min_length=1, max_length=250)
    project_id: UUID | None = None
    summary: str | None = Field(default=None, max_length=4000)
    problem: Html = None
    challenges: Html = None
    solution: Html = None
    architecture_html: Html = None
    architecture_media_id: UUID | None = None
    process: Html = None
    features: Html = None


class CaseStudyCreate(CaseStudyPatch):
    title: str = Field(min_length=1, max_length=250)


class TechnologyPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: Slug | None = None
    technology_group: str | None = Field(default=None, pattern=_pattern(TECHNOLOGY_GROUPS))
    icon_key: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    website_url: HttpUrl = None
    is_published: bool | None = None
    sort_order: int | None = Field(default=None, ge=0)


class TechnologyCreate(TechnologyPatch):
    name: str = Field(min_length=1, max_length=120)
    technology_group: str = Field(pattern=_pattern(TECHNOLOGY_GROUPS))


class CategoryPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: Slug | None = None
    sort_order: int | None = Field(default=None, ge=0)


class CategoryCreate(CategoryPatch):
    name: str = Field(min_length=1, max_length=120)


class PointIn(Strict):
    kind: str
    body: str = Field(min_length=1, max_length=4000)


class ServicePointIn(PointIn):
    kind: str = Field(pattern=_pattern(SERVICE_POINT_KINDS))


class ProjectPointIn(PointIn):
    kind: str = Field(pattern=_pattern(PROJECT_POINT_KINDS))


class ServicePointsPut(Strict):
    items: list[ServicePointIn] = Field(max_length=50)


class ProjectPointsPut(Strict):
    items: list[ProjectPointIn] = Field(max_length=50)


class TechnologyIdsPut(Strict):
    technology_ids: list[UUID] = Field(max_length=100)


class MediaItemIn(Strict):
    media_id: UUID
    kind: str
    caption: str | None = Field(default=None, max_length=500)
    alt_text: str | None = Field(default=None, max_length=500)


class ProjectMediaItemIn(MediaItemIn):
    kind: str = Field(default="screenshot", pattern=_pattern(PROJECT_MEDIA_ROLES))


class CaseStudyMediaItemIn(MediaItemIn):
    kind: str = Field(default="screenshot", pattern=_pattern(CASE_STUDY_MEDIA_KINDS))


class ProjectMediaPut(Strict):
    items: list[ProjectMediaItemIn] = Field(max_length=50)


class CaseStudyMediaPut(Strict):
    items: list[CaseStudyMediaItemIn] = Field(max_length=50)


class ResultIn(Strict):
    id: UUID | None = None  # present = update that result (verification kept only if unchanged)
    label: str = Field(min_length=1, max_length=200)
    value_text: str = Field(min_length=1, max_length=200)
    evidence_note: str = Field(min_length=1, max_length=4000)


class ResultsPut(Strict):
    items: list[ResultIn] = Field(max_length=30)


class VerifyResultRequest(Strict):
    client_approved: bool = False


class RelatedProjectsPut(Strict):
    project_ids: list[UUID] = Field(max_length=20)


class ReorderItem(Strict):
    id: UUID
    sort_order: int = Field(ge=0)


class ReorderPut(Strict):
    items: list[ReorderItem] = Field(min_length=1, max_length=200)


class PublishRequest(Strict):
    published_at: datetime | None = None


# ==== BE-6: products, updates, blog, testimonials, team ======================================
# (Same conventions as above: Public* outputs are separate from admin inputs.)

from app.core.constants import MILESTONE_STATES, PRODUCT_STATUSES, UPDATE_CATEGORIES  # noqa: E402


class ProductRef(BaseModel):
    slug: str
    name: str
    tagline: str | None
    logo: MediaOut | None


class MilestoneOut(BaseModel):
    title: str
    state: str


class FeatureOut(BaseModel):
    title: str
    description: str | None


class PublicProductSummary(BaseModel):
    slug: str
    name: str
    tagline: str | None
    category: str | None
    status: str
    release_date: date | None
    logo: MediaOut | None
    technologies: list[TechnologyOut]


class PublicProduct(PublicProductSummary):
    description: str | None
    features: list[FeatureOut]
    media: list[MediaItemOut]
    website_url: str | None
    docs_url: str | None
    seo: SeoOut


class PublicUpdateSummary(BaseModel):
    slug: str
    title: str
    description: str | None
    category: str
    published_at: datetime | None  # None only in draft previews
    cover: MediaOut | None
    project: ProjectRef | None
    product: ProductRef | None


class PublicUpdate(PublicUpdateSummary):
    body: str | None
    seo: SeoOut


class OngoingItem(BaseModel):
    slug: str
    name: str
    summary: str | None
    image: MediaOut | None
    status: str
    milestones: list[MilestoneOut]


class PublicOngoing(BaseModel):
    projects: list[OngoingItem]
    products: list[OngoingItem]


class TagOut(BaseModel):
    id: str
    name: str
    slug: str


class BlogCategoryOut(TagOut):
    pass


class PublicBlogPostSummary(BaseModel):
    slug: str
    title: str
    excerpt: str | None
    published_at: datetime | None  # None only in draft previews
    reading_minutes: int | None
    cover: MediaOut | None
    category: BlogCategoryOut | None
    tags: list[TagOut]
    author_name: str | None


class PublicBlogPost(PublicBlogPostSummary):
    body: str | None
    seo: SeoOut


class PublicTaxonomyCount(TagOut):
    post_count: int


class PublicTestimonial(BaseModel):
    author_name: str
    author_role: str | None
    company: str | None
    quote: str
    project: ProjectRef | None


class PublicTeamMember(BaseModel):
    name: str
    role_title: str
    bio: str | None
    photo: MediaOut | None


class SeoUrl(BaseModel):
    resource: str
    slug: str
    path: str
    lastmod: datetime | None


class ProductPatch(ContentPatch):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    tagline: str | None = Field(default=None, max_length=300)
    description: Html = None
    category: str | None = Field(default=None, max_length=120)
    status: str | None = Field(default=None, pattern=_pattern(PRODUCT_STATUSES))
    release_date: date | None = None
    website_url: HttpUrl = None
    docs_url: HttpUrl = None
    logo_media_id: UUID | None = None


class ProductCreate(ProductPatch):
    name: str = Field(min_length=1, max_length=200)


class FeatureIn(Strict):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class ProductFeaturesPut(Strict):
    items: list[FeatureIn] = Field(max_length=50)


class ProductMediaItemIn(Strict):
    media_id: UUID
    caption: str | None = Field(default=None, max_length=500)
    alt_text: str | None = Field(default=None, max_length=500)


class ProductMediaPut(Strict):
    items: list[ProductMediaItemIn] = Field(max_length=50)


class MilestoneIn(Strict):
    title: str = Field(min_length=1, max_length=250)
    state: str = Field(default="planned", pattern=_pattern(MILESTONE_STATES))
    is_public: bool = True


class MilestonesPut(Strict):
    items: list[MilestoneIn] = Field(max_length=50)


class UpdatePatch(ContentPatch):
    title: str | None = Field(default=None, min_length=1, max_length=250)
    description: str | None = Field(default=None, max_length=1000)
    body: Html = None
    category: str | None = Field(default=None, pattern=_pattern(UPDATE_CATEGORIES))
    cover_media_id: UUID | None = None
    project_id: UUID | None = None
    product_id: UUID | None = None


class UpdateCreate(UpdatePatch):
    title: str = Field(min_length=1, max_length=250)
    category: str = Field(pattern=_pattern(UPDATE_CATEGORIES))


class BlogPostPatch(ContentPatch):
    title: str | None = Field(default=None, min_length=1, max_length=250)
    excerpt: str | None = Field(default=None, max_length=1000)
    body: Html = None
    cover_media_id: UUID | None = None
    category_id: UUID | None = None
    reading_minutes: int | None = Field(default=None, ge=1, le=600)
    author_id: UUID | None = None


class BlogPostCreate(BlogPostPatch):
    title: str = Field(min_length=1, max_length=250)


class TagIdsPut(Strict):
    tag_ids: list[UUID] = Field(max_length=30)


class NamedPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: Slug | None = None


class NamedCreate(NamedPatch):
    name: str = Field(min_length=1, max_length=120)


class TestimonialPatch(Strict):
    author_name: str | None = Field(default=None, min_length=1, max_length=200)
    author_role: str | None = Field(default=None, max_length=200)
    company: str | None = Field(default=None, max_length=200)
    quote: str | None = Field(default=None, min_length=1, max_length=2000)
    project_id: UUID | None = None
    sort_order: int | None = Field(default=None, ge=0)
    visibility: str | None = Field(default=None, pattern=_pattern(VISIBILITIES))


class TestimonialCreate(TestimonialPatch):
    author_name: str = Field(min_length=1, max_length=200)
    quote: str = Field(min_length=1, max_length=2000)


class ApproveRequest(Strict):
    consent_note: str = Field(min_length=1, max_length=2000)


class TeamPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    role_title: str | None = Field(default=None, min_length=1, max_length=200)
    bio: str | None = Field(default=None, max_length=4000)
    photo_media_id: UUID | None = None
    sort_order: int | None = Field(default=None, ge=0)
    is_published: bool | None = None


class TeamCreate(TeamPatch):
    name: str = Field(min_length=1, max_length=200)
    role_title: str = Field(min_length=1, max_length=200)
