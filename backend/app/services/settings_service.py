"""Website settings: validated groups and their public projection (plan BE-8)."""

from __future__ import annotations

import logging
from typing import Any, TypeVar
from uuid import UUID

from fastapi import Request
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import NotFoundError, UnprocessableError
from app.models import MediaAsset, SiteSetting, User
from app.schemas.settings import (
    MEDIA_FIELDS,
    SETTINGS_MODELS,
    CompanySettings,
    ContactSettings,
    FooterSettings,
    NavigationSettings,
    SeoDefaultSettings,
    SocialSettings,
    ThemeSettings,
)
from app.services.auth_service import _record_audit
from app.services.content_common import MediaLookup
from app.storage import StorageBackend

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


def _model_for(key: str) -> type[BaseModel]:
    model = SETTINGS_MODELS.get(key)
    if model is None:
        raise NotFoundError("Unknown settings group.")
    return model


def _load(session: Session, key: str, model: type[T]) -> T:  # noqa: UP047 - mypy 1.x
    """Stored value as its model; a legacy or hand-edited bad row falls back to defaults
    so one broken group cannot take the public site down."""
    row = session.get(SiteSetting, key)
    if row is None:
        return model()
    try:
        return model.model_validate(row.value)
    except ValidationError:
        logger.warning("Stored settings group %s is invalid; using defaults", key)
        return model()


def get_setting(session: Session, key: str) -> dict[str, Any]:
    model = _model_for(key)
    row = session.get(SiteSetting, key)
    return {
        "key": key,
        "value": _load(session, key, model).model_dump(mode="json"),
        "updated_at": row.updated_at if row else None,
        "updated_by": str(row.updated_by) if row and row.updated_by else None,
    }


def put_setting(
    session: Session,
    key: str,
    payload: dict[str, Any],
    *,
    actor: User,
    request: Request,
) -> dict[str, Any]:
    """Replace a whole group. Unknown fields and invalid values are rejected."""
    model = _model_for(key)
    try:
        value = model.model_validate(payload)
    except ValidationError as exc:
        details = [
            {"field": ".".join(str(p) for p in ("body", *e["loc"])), "message": e["msg"]}
            for e in exc.errors()
        ]
        raise UnprocessableError("Request validation failed.", details=details) from None
    for field_name in MEDIA_FIELDS.get(key, ()):
        media_id: UUID | None = getattr(value, field_name)
        if media_id is None:
            continue
        asset = session.get(MediaAsset, media_id)
        if asset is None or not asset.mime_type.startswith("image/"):
            raise UnprocessableError(
                "Request validation failed.",
                details=[{"field": f"body.{field_name}", "message": "must be an existing image"}],
            )

    new = value.model_dump(mode="json")
    old = _load(session, key, model).model_dump(mode="json")
    row = session.get(SiteSetting, key)
    if row is None:
        session.add(SiteSetting(key=key, value=new, updated_by=actor.id))
    elif new != row.value:
        row.value = new
        row.updated_by = actor.id
    changed = sorted(name for name in new if new[name] != old.get(name))
    if changed:
        _record_audit(
            session,
            action="settings.update",
            actor_id=actor.id,
            entity_type="site_setting",
            entity_id=None,
            request=request,
            metadata={"key": key, "changed": changed},
        )
    session.commit()
    return get_setting(session, key)


def referenced_media_ids(session: Session) -> list[UUID]:
    """Media used by settings, one entry per use (for the media delete guard)."""
    found: list[UUID] = []
    for key, fields in MEDIA_FIELDS.items():
        group = _load(session, key, SETTINGS_MODELS[key])
        found.extend(v for name in fields if (v := getattr(group, name)) is not None)
    return found


def public_site(session: Session, storage: StorageBackend) -> dict[str, Any]:
    app_settings = settings
    company = _load(session, "company", CompanySettings)
    seo = _load(session, "seo_defaults", SeoDefaultSettings)
    media = MediaLookup(
        session,
        storage,
        {company.logo_light_media_id, company.logo_dark_media_id, seo.og_image_media_id},
    )
    navigation = _load(session, "navigation", NavigationSettings)
    captcha = (
        {"provider": app_settings.captcha_provider, "site_key": app_settings.captcha_site_key}
        if app_settings.captcha_provider != "none" and app_settings.captcha_site_key
        else None
    )
    return {
        "name": company.name,
        "tagline": company.tagline,
        "short_description": company.short_description,
        "logo_light": media.out(company.logo_light_media_id),
        "logo_dark": media.out(company.logo_dark_media_id),
        "contact": _load(session, "contact", ContactSettings).model_dump(),
        "social": _load(session, "social", SocialSettings).model_dump()["links"],
        "navigation": [i.model_dump() for i in navigation.items if i.visible],
        "footer": _load(session, "footer", FooterSettings).model_dump(),
        "theme": _load(session, "theme", ThemeSettings).model_dump(),
        "captcha": captcha,
        "seo_defaults": {
            **seo.model_dump(exclude={"og_image_media_id"}),
            "og_image": media.out(seo.og_image_media_id),
        },
    }
