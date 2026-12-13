from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.core.config import settings
from app.core.rate_limit import enforce_login_rate_limit
from app.core.security import decode_access_token
from app.models.auth import User
from app.schemas import responses as out
from app.services.auth_service import (
    authenticate_user,
    consume_one_time_token,
    create_one_time_token,
    create_session_tokens,
    get_user_by_email,
    get_user_by_id,
    refresh_family_is_active,
    revoke_refresh_family,
    revoke_refresh_token,
    revoke_user_sessions,
    rotate_refresh_token,
    user_payload,
)
from app.services.mailer import get_mailer

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=1024)


class PasswordChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)


class OneTimeTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=256)
    password: str = Field(min_length=12, max_length=1024)


class PasswordResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr


def _set_login_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
) -> None:
    csrf_token = uuid4().hex
    secure = settings.environment.strip().lower() not in {"development", "dev", "test"}
    response.set_cookie(
        key=settings.cookie_access_name,
        value=access_token,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=60 * settings.jwt_access_token_expiry_minutes,
    )
    response.set_cookie(
        key=settings.cookie_refresh_name,
        value=refresh_token,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/api/v1/auth",
        max_age=60 * 60 * 24 * settings.jwt_refresh_token_expiry_days,
    )
    response.set_cookie(
        key=settings.cookie_csrf_name,
        value=csrf_token,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=60 * 60 * 24 * settings.jwt_refresh_token_expiry_days,
    )
    response.headers["X-CSRF-Token"] = csrf_token


def _clear_auth_cookies(response: Response) -> None:
    secure = settings.environment.strip().lower() not in {"development", "dev", "test"}
    for name, path in (
        (settings.cookie_access_name, "/"),
        (settings.cookie_refresh_name, "/api/v1/auth"),
        (settings.cookie_csrf_name, "/"),
    ):
        response.delete_cookie(
            key=name,
            path=path,
            secure=secure,
            httponly=name != settings.cookie_csrf_name,
            samesite="lax",
        )


def _refresh_token_from_request(request: Request) -> str | None:
    token = request.cookies.get(settings.cookie_refresh_name)
    if token:
        return token
    return None


@router.post("/login", response_model=out.one(out.UserEnvelope))
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    enforce_login_rate_limit(
        request.client.host if request.client else "unknown",
        str(payload.email),
    )
    user = authenticate_user(
        session,
        str(payload.email),
        payload.password,
        request=request,
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    tokens = create_session_tokens(session, user, request)
    _set_login_cookies(response, tokens["access_token"], tokens["refresh_token"])
    return {"data": {"user": user_payload(user)}}


@router.get("/me", response_model=out.one(out.UserEnvelope))
def me(user: User = Depends(current_user)) -> dict[str, Any]:  # noqa: B008
    return {"data": {"user": user_payload(user)}}


@router.post("/refresh", response_model=out.one(out.UserEnvelope))
def refresh(
    request: Request,
    response: Response,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    refresh_token = _refresh_token_from_request(request)
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalid",
        )
    try:
        tokens = rotate_refresh_token(session, refresh_token, request)
    except HTTPException:
        _clear_auth_cookies(response)
        raise
    _set_login_cookies(response, tokens["access_token"], tokens["refresh_token"])
    return {"data": {"user": _current_user_payload_from_token(session, tokens["access_token"])}}


def _current_user_payload_from_token(session: Session, access_token: str) -> dict[str, Any]:
    claims = decode_access_token(access_token)
    user_id = UUID(str(claims["sub"]))
    user = get_user_by_id(session, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session invalid")
    return user_payload(user)


@router.post("/logout", response_model=out.StatusMessage)
def logout(
    request: Request,
    response: Response,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, str]:
    refresh_token = request.cookies.get(settings.cookie_refresh_name)
    if refresh_token:
        revoke_refresh_token(session, refresh_token, request=request)
    else:
        token = request.cookies.get(settings.cookie_access_name)
        if token:
            claims: dict[str, Any] | None = None
            try:
                claims = decode_access_token(token)
            except HTTPException:
                claims = None
            if claims is not None:
                try:
                    family_id = UUID(str(claims["family_id"]))
                    user_id = UUID(str(claims["sub"]))
                except (KeyError, TypeError, ValueError):
                    pass
                else:
                    if refresh_family_is_active(session, user_id, family_id):
                        revoke_refresh_family(
                            session,
                            family_id,
                            actor_id=user_id,
                            request=request,
                        )
                        session.commit()
    _clear_auth_cookies(response)
    return {"status": "logged_out"}


@router.post("/change-password", response_model=out.StatusMessage)
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    user: User = Depends(current_user),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, str]:
    from app.core.security import hash_password, verify_password

    try:
        valid = verify_password(payload.current_password, user.password_hash)
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    access_token = request.cookies.get(settings.cookie_access_name)
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    claims = decode_access_token(access_token)
    try:
        current_family_id = UUID(str(claims["family_id"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        ) from exc
    revoke_user_sessions(
        session,
        user.id,
        except_family_id=current_family_id,
        request=request,
    )
    session.commit()
    return {"status": "password_changed"}


@router.post("/accept-invite", response_model=out.one(out.UserEnvelope))
def accept_invitation(
    payload: OneTimeTokenRequest,
    response: Response,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    user = consume_one_time_token(session, payload.token, "invite", payload.password)
    tokens = create_session_tokens(session, user)
    _set_login_cookies(response, tokens["access_token"], tokens["refresh_token"])
    return {"data": {"user": user_payload(user)}}


@router.post("/reset-password", response_model=out.StatusMessage)
def reset_password(
    payload: OneTimeTokenRequest,
    response: Response,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, str]:
    consume_one_time_token(session, payload.token, "reset", payload.password)
    _clear_auth_cookies(response)
    return {"status": "password_reset"}


@router.post("/request-password-reset", response_model=out.StatusMessage)
def request_password_reset(
    payload: PasswordResetRequest,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, str]:
    user = get_user_by_email(session, str(payload.email))
    if user is not None:
        mailer = get_mailer()
        if not mailer.can_deliver_to_user:
            return {"status": "If that account exists, reset instructions have been sent."}
        token = create_one_time_token(
            session,
            user,
            "reset",
            lifetime=timedelta(hours=1),
        )
        session.commit()
        action_url = f"{settings.frontend_base_url.rstrip('/')}/reset-password?token={token}"
        mailer.send_action_link(
            user.email,
            "Reset your Savexa password",
            action_url,
        )
    return {"status": "If that account exists, reset instructions have been sent."}
