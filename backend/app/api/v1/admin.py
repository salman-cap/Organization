from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.config import settings
from app.models.auth import User
from app.schemas import responses as out
from app.services.auth_service import user_payload
from app.services.mailer import get_mailer
from app.services.user_service import (
    count_users,
    create_invitation,
    create_password_reset,
    get_user,
    list_users,
    revoke_sessions_for_user,
    update_user,
)
from app.utils.pagination import Pagination, paginated

router = APIRouter(prefix="/admin", tags=["admin"])


class UserInviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    role: str = Field(pattern=r"^(admin|editor)$")


class UserUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str | None = Field(default=None, pattern=r"^(admin|editor)$")
    is_active: bool | None = None


@router.get(
    "/users",
    dependencies=[Depends(require_permission("user:read"))],
    response_model=out.page(out.UserOut),
)
def get_users(
    pagination: Pagination,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    total = count_users(session)
    users = list_users(session, offset=pagination.offset, limit=pagination.limit)
    return paginated(users, total, pagination)


@router.get(
    "/users/{user_id}",
    dependencies=[Depends(require_permission("user:read"))],
    response_model=out.one(out.UserEnvelope),
)
def get_user_detail(
    user_id: UUID,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return {"data": {"user": get_user(session, user_id)}}


@router.post("/users", status_code=status.HTTP_201_CREATED, response_model=out.one(out.ActionLink))
def invite_user(
    payload: UserInviteRequest,
    request: Request,
    actor: User = Depends(require_permission("user:write")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    user, token = create_invitation(
        session,
        email=str(payload.email),
        full_name=payload.full_name,
        role_key=payload.role,
        actor=actor,
        request=request,
    )
    mailer = get_mailer()
    invite_url = f"{settings.frontend_base_url.rstrip('/')}/accept-invite?token={token}"
    mailer.send_action_link(user.email, "You're invited to Savexa", invite_url)
    result: dict[str, Any] = {"data": {"user": user_payload(user)}}
    if mailer.exposes_action_link:
        result["data"]["action_link"] = invite_url
    return result


@router.patch("/users/{user_id}", response_model=out.one(out.UserEnvelope))
def patch_user(
    user_id: UUID,
    payload: UserUpdateRequest,
    request: Request,
    actor: User = Depends(require_permission("user:write")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    result = update_user(
        session,
        user_id=user_id,
        actor=actor,
        request=request,
        role_key=payload.role,
        is_active=payload.is_active,
    )
    return {"data": {"user": result}}


@router.post("/users/{user_id}/reset-password", response_model=out.one(out.ActionLink))
def reset_user_password(
    user_id: UUID,
    request: Request,
    actor: User = Depends(require_permission("user:write")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    user, token = create_password_reset(
        session,
        user_id=user_id,
        actor=actor,
        request=request,
    )
    mailer = get_mailer()
    reset_url = f"{settings.frontend_base_url.rstrip('/')}/reset-password?token={token}"
    mailer.send_action_link(user.email, "Reset your Savexa password", reset_url)
    result: dict[str, Any] = {"data": {"status": "reset_link_sent"}}
    if mailer.exposes_action_link:
        result["data"]["action_link"] = reset_url
    return result


@router.post("/users/{user_id}/revoke-sessions", response_model=out.StatusMessage)
def revoke_user_session_tokens(
    user_id: UUID,
    request: Request,
    actor: User = Depends(require_permission("user:write")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, str]:
    revoke_sessions_for_user(
        session,
        user_id=user_id,
        actor=actor,
        request=request,
    )
    return {"status": "sessions_revoked"}
