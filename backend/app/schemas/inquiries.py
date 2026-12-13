"""Request schemas for the inquiry endpoints (plan BE-7)."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.core.constants import (
    INQUIRY_CONTACT_METHODS,
    INQUIRY_MIN_DESCRIPTION_LENGTH,
    INQUIRY_PROJECT_TYPES,
    INQUIRY_STATUSES,
)

_Stripped = StringConstraints(strip_whitespace=True)
_PROJECT_TYPE = f"^({'|'.join(INQUIRY_PROJECT_TYPES)})$"
_CONTACT = f"^({'|'.join(INQUIRY_CONTACT_METHODS)})$"
_STATUS = f"^({'|'.join(INQUIRY_STATUSES)})$"


class InquiryForm(BaseModel):
    """The public contact form. Field names are the multipart field names.

    Unknown fields are ignored on purpose: browsers and bots add fields, and rejecting them would
    only tell a bot which fields matter. Every known field is validated.
    """

    full_name: Annotated[str, _Stripped, Field(min_length=2, max_length=200)]
    email: EmailStr
    phone: Annotated[str, _Stripped, Field(pattern=r"^[0-9+()\-.\s]{5,50}$")] | None = None
    company: Annotated[str, _Stripped, Field(max_length=200)] | None = None
    project_type: Annotated[str, Field(pattern=_PROJECT_TYPE)]
    budget_range: Annotated[str, _Stripped, Field(max_length=100)] | None = None
    description: Annotated[
        str, _Stripped, Field(min_length=INQUIRY_MIN_DESCRIPTION_LENGTH, max_length=5000)
    ]
    preferred_contact: Annotated[str, Field(pattern=_CONTACT)] = "email"
    consent: bool
    source_page: Annotated[str, _Stripped, Field(max_length=2048)] | None = None
    # Anti-abuse fields. ``website`` is a honeypot: real visitors never see or fill it.
    website: str | None = None
    form_token: str | None = Field(default=None, max_length=2048)
    captcha_token: str | None = Field(default=None, max_length=4096)

    @field_validator("phone", "company", "budget_range", "source_page", mode="before")
    @classmethod
    def _blank_is_none(cls, value: Any) -> Any:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("consent")
    @classmethod
    def _consent_required(cls, value: bool) -> bool:
        if not value:
            raise ValueError("You must agree to be contacted to submit this form.")
        return value


class InquiryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Annotated[str, Field(pattern=_STATUS)] | None = None
    assigned_to: UUID | None = None


class NoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: Annotated[str, _Stripped, Field(min_length=1, max_length=5000)]
