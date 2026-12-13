from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.security import (
    burn_password_verification,
    create_access_token,
    hash_opaque_token,
    hash_password,
    new_opaque_token,
    verify_password,
)
from app.models import AuditLog, OneTimeToken, Permission, RefreshToken, Role, User
from app.utils.net import client_ip


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _record_audit(
    session: Session,
    *,
    action: str,
    actor_id: UUID | None,
    entity_type: str,
    entity_id: UUID | None,
    request: Request | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            metadata_json=metadata,
            ip=client_ip(request),
            user_agent=request.headers.get("user-agent", "")[:255] if request else None,
        )
    )


def _record_login_failure(
    session: Session,
    user: User | None,
    email: str,
    reason: str,
    request: Request | None,
) -> None:
    """Audited for investigation only; the client always gets the same generic answer."""
    _record_audit(
        session,
        action="auth.login_failed",
        actor_id=None,  # nobody has proved who they are
        entity_type="user",
        entity_id=user.id if user else None,
        request=request,
        metadata={"email": email.strip().lower()[:320], "reason": reason},
    )


def get_user_by_email(
    session: Session,
    email: str,
    *,
    include_inactive: bool = False,
    for_update: bool = False,
) -> User | None:
    query = (
        select(User)
        .options(selectinload(User.roles).selectinload(Role.permissions))
        .where(User.email == email.strip().casefold())
    )
    if not include_inactive:
        query = query.where(User.is_active.is_(True))
    if for_update:
        query = query.with_for_update()
    return session.scalar(query)


def get_user_by_id(session: Session, user_id: UUID) -> User | None:
    return session.scalar(
        select(User)
        .options(selectinload(User.roles).selectinload(Role.permissions))
        .where(User.id == user_id)
    )


def permission_keys(user: User) -> list[str]:
    return sorted({permission.key for role in user.roles for permission in role.permissions})


def user_payload(user: User) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "is_active": user.is_active,
        "roles": sorted(role.key for role in user.roles),
        "permissions": permission_keys(user),
        "must_change_password": user.must_change_password,
    }


def authenticate_user(
    session: Session,
    email: str,
    password: str,
    *,
    request: Request | None = None,
    now: datetime | None = None,
) -> User | None:
    current_time = now or datetime.now(UTC)
    user = get_user_by_email(
        session,
        email,
        include_inactive=True,
        for_update=True,
    )
    reason: str | None = None
    if user is None:
        reason = "unknown_account"
    elif not user.is_active:
        reason = "inactive"
    elif user.locked_until and _utc(user.locked_until) > current_time:
        reason = "locked"
    if user is None or reason:
        burn_password_verification(password)
        _record_login_failure(session, user, email, reason or "unknown_account", request)
        session.commit()
        return None

    try:
        valid_password = verify_password(password, user.password_hash)
    except ValueError:
        valid_password = False

    if not valid_password:
        user.failed_login_count += 1
        threshold = settings.login_lockout_threshold
        if user.failed_login_count >= threshold:
            backoff = min(
                settings.login_lockout_base_seconds * (2 ** (user.failed_login_count - threshold)),
                86_400,
            )
            user.locked_until = current_time + timedelta(seconds=backoff)
            _record_audit(
                session,
                action="auth.account_locked",
                actor_id=user.id,
                entity_type="user",
                entity_id=user.id,
                request=request,
                metadata={"lockout_seconds": backoff},
            )
        _record_login_failure(session, user, email, "bad_password", request)
        session.commit()
        return None

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = current_time
    _record_audit(
        session,
        action="auth.login",
        actor_id=user.id,
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    session.commit()
    return get_user_by_id(session, user.id)


def create_session_tokens(
    session: Session,
    user: User,
    request: Request | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, str]:
    current_time = now or datetime.now(UTC)
    raw_token = new_opaque_token()
    family_id = uuid4()
    family_expires_at = current_time + timedelta(days=settings.jwt_refresh_token_max_age_days)
    expires_at = min(
        current_time + timedelta(days=settings.jwt_refresh_token_expiry_days),
        family_expires_at,
    )
    refresh_row = RefreshToken(
        user_id=user.id,
        family_id=family_id,
        family_expires_at=family_expires_at,
        token_hash=hash_opaque_token(raw_token),
        expires_at=expires_at,
        user_agent=request.headers.get("user-agent", "")[:255] if request else None,
        ip=client_ip(request),
    )
    session.add(refresh_row)
    session.flush()
    access_token = create_access_token(
        str(user.id),
        claims={
            "token_type": "access",
            "family_id": str(family_id),
        },
    )
    session.commit()
    return {"access_token": access_token, "refresh_token": raw_token}


def rotate_refresh_token(
    session: Session,
    raw_token: str,
    request: Request | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, str]:
    current_time = now or datetime.now(UTC)
    old_row = session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_opaque_token(raw_token))
        .with_for_update()
    )
    if old_row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalid",
        )

    if old_row.revoked_at is not None or old_row.replaced_by_id is not None:
        session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.family_id == old_row.family_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=current_time)
        )
        _record_audit(
            session,
            action="auth.refresh_reuse_detected",
            actor_id=old_row.user_id,
            entity_type="refresh_token_family",
            entity_id=old_row.family_id,
            request=request,
        )
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalid",
        )

    user = get_user_by_id(session, old_row.user_id)
    if (
        user is None
        or not user.is_active
        or _utc(old_row.expires_at) <= current_time
        or _utc(old_row.family_expires_at) <= current_time
    ):
        old_row.revoked_at = current_time
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalid",
        )

    next_raw_token = new_opaque_token()
    next_expires_at = min(
        current_time + timedelta(days=settings.jwt_refresh_token_expiry_days),
        _utc(old_row.family_expires_at),
    )
    next_row = RefreshToken(
        user_id=user.id,
        family_id=old_row.family_id,
        family_expires_at=old_row.family_expires_at,
        token_hash=hash_opaque_token(next_raw_token),
        expires_at=next_expires_at,
        user_agent=request.headers.get("user-agent", "")[:255] if request else None,
        ip=client_ip(request),
    )
    session.add(next_row)
    session.flush()
    old_row.revoked_at = current_time
    old_row.replaced_by_id = next_row.id
    access_token = create_access_token(
        str(user.id),
        claims={
            "token_type": "access",
            "family_id": str(old_row.family_id),
        },
    )
    _record_audit(
        session,
        action="auth.refresh",
        actor_id=user.id,
        entity_type="refresh_token_family",
        entity_id=old_row.family_id,
        request=request,
    )
    session.commit()
    return {"access_token": access_token, "refresh_token": next_raw_token}


def refresh_family_is_active(
    session: Session,
    user_id: UUID,
    family_id: UUID,
    *,
    now: datetime | None = None,
) -> bool:
    current_time = now or datetime.now(UTC)
    row = session.scalar(
        select(RefreshToken.id)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.family_id == family_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > current_time,
            RefreshToken.family_expires_at > current_time,
        )
        .limit(1)
    )
    return row is not None


def revoke_refresh_family(
    session: Session,
    family_id: UUID,
    *,
    actor_id: UUID | None,
    request: Request | None = None,
    action: str = "auth.logout",
) -> None:
    now = datetime.now(UTC)
    session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.family_id == family_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    _record_audit(
        session,
        action=action,
        actor_id=actor_id,
        entity_type="refresh_token_family",
        entity_id=family_id,
        request=request,
    )


def revoke_refresh_token(
    session: Session,
    raw_token: str,
    *,
    request: Request | None = None,
) -> bool:
    refresh_row = session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_opaque_token(raw_token))
        .with_for_update()
    )
    if refresh_row is None:
        return False
    revoke_refresh_family(
        session,
        refresh_row.family_id,
        actor_id=refresh_row.user_id,
        request=request,
    )
    session.commit()
    return True


def revoke_user_sessions(
    session: Session,
    user_id: UUID,
    *,
    except_family_id: UUID | None = None,
    request: Request | None = None,
) -> None:
    now = datetime.now(UTC)
    query = update(RefreshToken).where(
        RefreshToken.user_id == user_id,
        RefreshToken.revoked_at.is_(None),
    )
    if except_family_id is not None:
        query = query.where(RefreshToken.family_id != except_family_id)
    session.execute(query.values(revoked_at=now))
    _record_audit(
        session,
        action="auth.sessions_revoked",
        actor_id=user_id,
        entity_type="user",
        entity_id=user_id,
        request=request,
    )


def create_one_time_token(
    session: Session,
    user: User,
    purpose: str,
    *,
    lifetime: timedelta,
) -> str:
    now = datetime.now(UTC)
    session.execute(
        update(OneTimeToken)
        .where(
            OneTimeToken.user_id == user.id,
            OneTimeToken.purpose == purpose,
            OneTimeToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw_token = new_opaque_token()
    session.add(
        OneTimeToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_opaque_token(raw_token),
            expires_at=now + lifetime,
        )
    )
    session.flush()
    return raw_token


def consume_one_time_token(
    session: Session,
    raw_token: str,
    purpose: str,
    password: str,
) -> User:
    now = datetime.now(UTC)
    token_row = session.scalar(
        select(OneTimeToken)
        .where(
            OneTimeToken.token_hash == hash_opaque_token(raw_token),
            OneTimeToken.purpose == purpose,
            OneTimeToken.used_at.is_(None),
        )
        .with_for_update()
    )
    if token_row is None or _utc(token_row.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This link is invalid or expired.",
        )

    user = get_user_by_id(session, token_row.user_id)
    if user is None or (purpose == "reset" and not user.is_active):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This link is invalid or expired.",
        )
    if purpose == "invite" and user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This link is invalid or expired.",
        )
    token_row.used_at = now
    user.password_hash = hash_password(password)
    if purpose == "invite":
        user.is_active = True
    user.must_change_password = False
    user.failed_login_count = 0
    user.locked_until = None
    revoke_user_sessions(session, user.id)
    _record_audit(
        session,
        action=f"auth.{purpose}_accepted",
        actor_id=user.id,
        entity_type="user",
        entity_id=user.id,
    )
    session.commit()
    return user


def require_role(session: Session, role_key: str) -> Role:
    role = session.scalar(select(Role).where(Role.key == role_key))
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Required role is not configured.",
        )
    return role


def require_permission(session: Session, permission_key: str) -> Permission:
    permission = session.scalar(select(Permission).where(Permission.key == permission_key))
    if permission is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Required permission is not configured.",
        )
    return permission
