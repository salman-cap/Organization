"""Domain constants shared by models, schemas and services.

Each tuple is the single source for a VARCHAR + CHECK column (decision D5). Migrations copy
the literal values on purpose: a migration must describe the schema as it was then, so a
later change here needs a new migration, never an edit to an old one.
"""

from __future__ import annotations

from typing import Final

# Content workflow (plan §3.5): draft → in_review → published → archived.
PUBLICATION_STATES: Final = ("draft", "in_review", "published", "archived")
# Independent of publication: a published item can be withdrawn by making it private (D10).
VISIBILITIES: Final = ("public", "private")

DEFAULT_PUBLICATION_STATE: Final = "draft"
DEFAULT_VISIBILITY: Final = "private"

# Projects and case studies
PROJECT_LIFECYCLE_STATUSES: Final = (
    "planned",
    "in_progress",
    "on_hold",
    "completed",
    "available_for_collaboration",
)
PROJECT_POINT_KINDS: Final = ("objective", "challenge", "solution", "feature")
PROJECT_MEDIA_ROLES: Final = ("screenshot",)
CASE_STUDY_MEDIA_KINDS: Final = ("screenshot", "architecture")

# Services, products, updates
SERVICE_POINT_KINDS: Final = ("problem", "included", "process_step")
PRODUCT_STATUSES: Final = ("in_development", "beta", "released", "maintenance", "discontinued")
UPDATE_CATEGORIES: Final = (
    "project_update",
    "product_announcement",
    "company_news",
    "milestone",
    "new_service",
)
MILESTONE_STATES: Final = ("completed", "next", "planned")

# Inquiries
INQUIRY_PROJECT_TYPES: Final = (
    "new_website",
    "web_application",
    "android_application",
    "complete_product",
    "bug_fixing",
    "feature_enhancement",
    "monthly_maintenance",
    "other",
)
INQUIRY_CONTACT_METHODS: Final = ("email", "phone", "whatsapp")
INQUIRY_STATUSES: Final = (
    "new",
    "reviewed",
    "contacted",
    "proposal_sent",
    "in_discussion",
    "converted",
    "closed",
)
ATTACHMENT_SCAN_STATUSES: Final = ("pending", "clean", "infected", "skipped")
INQUIRY_MIN_DESCRIPTION_LENGTH: Final = 30

# Shared media library (media_assets.kind). Mirrors ck_media_assets_kind in migration 0002.
MEDIA_KINDS: Final = ("project", "product", "company", "blog", "logo", "other")
