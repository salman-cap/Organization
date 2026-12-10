"""Short-lived signed tokens that let an editor view a draft in public shape (plan §4.2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt

from app.core.config import settings
from app.core.errors import NotFoundError

PREVIEW_TTL = timedelta(minutes=30)
_TYPE = "preview"


def create_preview_token(resource: str, entity_id: UUID) -> str:
    now = datetime.now(UTC)
    claims = {
        "token_type": _TYPE,
        "res": resource,
        "sub": str(entity_id),
        "iat": now,
        "exp": now + PREVIEW_TTL,
    }
    return jwt.encode(claims, settings.jwt_secret_key.get_secret_value(), settings.jwt_algorithm)


def read_preview_token(token: str) -> tuple[str, UUID]:
    """Return ``(resource, id)``. Any failure is a generic 404: a token's validity is not leaked."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub", "res"]},
        )
        if claims.get("token_type") != _TYPE:
            raise ValueError("wrong token type")
        return str(claims["res"]), UUID(str(claims["sub"]))
    except (jwt.PyJWTError, ValueError) as exc:
        raise NotFoundError("Not found.") from exc
