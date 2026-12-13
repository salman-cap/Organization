"""One validated model per website-settings group, plus the public site projection (BE-8)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

from app.schemas.content import HttpUrl, MediaOut


class _Group(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _href(value: str) -> str:
    """A site-relative path or an http(s) URL; never ``javascript:`` or ``//host``."""
    # Browsers drop tabs/newlines and read "\\" as "/", either of which can escape the site.
    if any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError("must not contain spaces or control characters")
    relative = value.startswith("/") and not value.startswith("//") and "\\" not in value
    if relative or value.lower().startswith(("http://", "https://")):
        return value
    raise ValueError("must be a path starting with / or an http(s) URL")


Href = Annotated[str, Field(min_length=1, max_length=2048), AfterValidator(_href)]
Label = Annotated[str, Field(min_length=1, max_length=60)]
Colour = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class CompanySettings(_Group):
    name: str = Field(default="Savexa", min_length=1, max_length=120)
    tagline: str | None = Field(default=None, max_length=200)
    short_description: str | None = Field(default=None, max_length=500)
    logo_light_media_id: UUID | None = None
    logo_dark_media_id: UUID | None = None


class ContactSettings(_Group):
    email: EmailStr | None = None
    phone: str | None = Field(default=None, pattern=r"^[0-9+()\-.\s]{5,50}$")
    whatsapp: str | None = Field(default=None, pattern=r"^[0-9+()\-.\s]{5,50}$")
    address: str | None = Field(default=None, max_length=500)
    business_hours: str | None = Field(default=None, max_length=200)


class SocialLink(_Group):
    platform: str = Field(pattern=r"^[a-z0-9_-]{2,30}$")
    url: HttpUrl


class SocialSettings(_Group):
    links: list[SocialLink] = Field(default_factory=list, max_length=15)


class SeoDefaultSettings(_Group):
    title_suffix: str | None = Field(default=None, max_length=60)
    default_title: str | None = Field(default=None, max_length=70)
    default_description: str | None = Field(default=None, max_length=200)
    og_image_media_id: UUID | None = None


class FooterLink(_Group):
    label: Label
    href: Href


class FooterColumn(_Group):
    title: Label
    links: list[FooterLink] = Field(default_factory=list, max_length=10)


class FooterSettings(_Group):
    text: str | None = Field(default=None, max_length=500)
    copyright: str | None = Field(default=None, max_length=200)
    columns: list[FooterColumn] = Field(default_factory=list, max_length=5)


class NavigationItem(_Group):
    label: Label
    href: Href
    visible: bool = True


class NavigationSettings(_Group):
    items: list[NavigationItem] = Field(default_factory=list, max_length=12)


class ThemeSettings(_Group):
    primary_color: Colour | None = None
    accent_color: Colour | None = None


SETTINGS_MODELS: dict[str, type[BaseModel]] = {
    "company": CompanySettings,
    "contact": ContactSettings,
    "social": SocialSettings,
    "seo_defaults": SeoDefaultSettings,
    "footer": FooterSettings,
    "navigation": NavigationSettings,
    "theme": ThemeSettings,
}
# Setting fields that point at media_assets (JSON, so there is no foreign key to discover).
MEDIA_FIELDS: dict[str, tuple[str, ...]] = {
    "company": ("logo_light_media_id", "logo_dark_media_id"),
    "seo_defaults": ("og_image_media_id",),
}


class PublicNavigationItem(BaseModel):
    label: str
    href: str


class PublicSeoDefaults(BaseModel):
    title_suffix: str | None = None
    default_title: str | None = None
    default_description: str | None = None
    og_image: MediaOut | None = None


class PublicCaptcha(BaseModel):
    provider: str
    site_key: str


class PublicSite(BaseModel):
    name: str
    content_version: str = "0"  # changes whenever public content does
    tagline: str | None = None
    short_description: str | None = None
    logo_light: MediaOut | None = None
    logo_dark: MediaOut | None = None
    contact: ContactSettings
    social: list[SocialLink]
    navigation: list[PublicNavigationItem]
    footer: FooterSettings
    theme: ThemeSettings
    seo_defaults: PublicSeoDefaults
    captcha: PublicCaptcha | None = None  # present only when a provider is configured
