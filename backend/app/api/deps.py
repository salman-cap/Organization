from __future__ import annotations

from collections.abc import Callable, Generator
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import PermissionDeniedError
from app.core.security import decode_access_token
from app.db.session import get_session_factory
from app.models.auth import User
from app.services.auth_service import (
    get_user_by_id,
    permission_keys,
    refresh_family_is_active,
)


def get_db() -> Generator[Session, None, None]:
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()


def current_user(request: Request, session: Session = Depends(get_db)) -> User:  # noqa: B008
    token = request.cookies.get(settings.cookie_access_name)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    payload = decode_access_token(token)
    if payload.get("token_type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    try:
        user_id = UUID(str(payload.get("sub")))
        family_id = UUID(str(payload.get("family_id")))
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        ) from exc

    user = get_user_by_id(session, user_id)
    if (
        user is None
        or not user.is_active
        or not refresh_family_is_active(session, user_id, family_id)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return user


def require_permission(permission: str) -> Callable[..., User]:
    def guard(
        user: User = Depends(current_user),  # noqa: B008
    ) -> User:
        if user.must_change_password:
            # Bootstrapped and invited accounts must choose their own password first. Only
            # routes that use current_user directly (/auth/me, change-password, logout,
            # refresh) stay reachable.
            raise PermissionDeniedError(
                "You must change your password before continuing.",
                code="password_change_required",
            )
        if permission not in permission_keys(user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Permission denied",
            )
        return user

    guard.__required_permission__ = permission  # type: ignore[attr-defined]
    return guard
