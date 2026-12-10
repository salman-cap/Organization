from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any
from uuid import UUID

from fastapi import HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.security import hash_password
from app.models import Role, User
from app.services.auth_service import (
    _record_audit,
    create_one_time_token,
    get_user_by_id,
    require_role,
    revoke_user_sessions,
    user_payload,
)


def list_users(session: Session, *, offset: int, limit: int) -> list[dict[str, Any]]:
    users = session.scalars(
        select(User)
        .options(selectinload(User.roles).selectinload(Role.permissions))
        .order_by(User.created_at.desc(), User.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return [user_payload(user) for user in users]


def get_user(session: Session, user_id: UUID) -> dict[str, Any]:
    user = get_user_by_id(session, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user_payload(user)


def count_users(session: Session) -> int:
    return int(session.scalar(select(func.count()).select_from(User)) or 0)


def create_invitation(
    session: Session,
    *,
    email: str,
    full_name: str,
    role_key: str,
    actor: User,
    request: Request,
) -> tuple[User, str]:
    normalized_email = email.strip().casefold()
    if session.scalar(select(User.id).where(User.email == normalized_email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email exists.",
        )
    if role_key == "super_admin":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Super Admin accounts can only be created through the bootstrap process.",
        )

    role = require_role(session, role_key)
    user = User(
        email=normalized_email,
        full_name=full_name.strip(),
        password_hash=hash_password(secrets.token_urlsafe(40)),
        is_active=False,
        must_change_password=True,
    )
    user.roles.append(role)
    session.add(user)
    session.flush()
    token = create_one_time_token(
        session,
        user,
        "invite",
        lifetime=timedelta(days=2),
    )
    _record_audit(
        session,
        action="user.invited",
        actor_id=actor.id,
        entity_type="user",
        entity_id=user.id,
        request=request,
        metadata={"email": normalized_email, "role": role_key},
    )
    session.commit()
    refreshed_user = get_user_by_id(session, user.id)
    if refreshed_user is None:
        raise RuntimeError("The invited user could not be reloaded after commit.")
    return refreshed_user, token


def create_password_reset(
    session: Session,
    *,
    user_id: UUID,
    actor: User,
    request: Request,
) -> tuple[User, str]:
    user = get_user_by_id(session, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User is disabled.")

    token = create_one_time_token(
        session,
        user,
        "reset",
        lifetime=timedelta(hours=1),
    )
    _record_audit(
        session,
        action="user.password_reset_requested",
        actor_id=actor.id,
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    session.commit()
    return user, token


def update_user(
    session: Session,
    *,
    user_id: UUID,
    actor: User,
    request: Request,
    role_key: str | None = None,
    is_active: bool | None = None,
) -> dict[str, Any]:
    user = get_user_by_id(session, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if user.id == actor.id and is_active is False:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You cannot disable your own account.",
        )

    changed: dict[str, Any] = {}
    if role_key is not None:
        if role_key == "super_admin":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Super Admin accounts cannot be assigned through this endpoint.",
            )
        if any(role.key == "super_admin" for role in user.roles):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Super Admin role assignments cannot be changed through this endpoint.",
            )
        new_role = require_role(session, role_key)
        old_roles = {role.key for role in user.roles}
        if old_roles != {role_key}:
            user.roles = [new_role]
            changed["role"] = {"from": sorted(old_roles), "to": role_key}

    if is_active is not None and user.is_active != is_active:
        if not is_active and any(role.key == "super_admin" for role in user.roles):
            super_admin_count = session.scalar(
                select(func.count(User.id))
                .join(User.roles)
                .where(User.is_active.is_(True), Role.key == "super_admin")
            )
            if int(super_admin_count or 0) <= 1:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="The last active Super Admin cannot be disabled.",
                )
        user.is_active = is_active
        changed["is_active"] = is_active

    if changed:
        if "role" in changed or changed.get("is_active") is False:
            revoke_user_sessions(session, user.id, request=request)
        _record_audit(
            session,
            action="user.updated",
            actor_id=actor.id,
            entity_type="user",
            entity_id=user.id,
            request=request,
            metadata=changed,
        )
        session.commit()
    refreshed_user = get_user_by_id(session, user.id)
    if refreshed_user is None:
        raise RuntimeError("The updated user could not be reloaded after commit.")
    return user_payload(refreshed_user)


def revoke_sessions_for_user(
    session: Session,
    *,
    user_id: UUID,
    actor: User,
    request: Request,
) -> None:
    user = get_user_by_id(session, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    revoke_user_sessions(session, user.id, request=request)
    _record_audit(
        session,
        action="user.sessions_revoked",
        actor_id=actor.id,
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    session.commit()
