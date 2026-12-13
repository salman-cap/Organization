"""Website settings, one validated document per group (plan BE-8)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.models.auth import User
from app.schemas import responses as out
from app.services import settings_service

router = APIRouter(prefix="/admin/settings", tags=["admin-settings"])


@router.get(
    "/{key}",
    dependencies=[Depends(require_permission("settings:read"))],
    response_model=out.one(out.SettingOut),
)
def get_setting(key: str, session: Session = Depends(get_db)) -> dict[str, Any]:  # noqa: B008
    return {"data": settings_service.get_setting(session, key)}


@router.put("/{key}", response_model=out.one(out.SettingOut))
def put_setting(
    key: str,
    request: Request,
    payload: Annotated[dict[str, Any], Body()],
    actor: User = Depends(require_permission("settings:write")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": settings_service.put_setting(session, key, payload, actor=actor, request=request)
    }
