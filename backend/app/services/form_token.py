"""Server-issued form timestamp for the inquiry form's minimum-fill-time check.

A client-supplied "time started" is trivially forged; a signed token minted when the form is
shown is not. Presenting a token that is too fresh (a bot posting instantly) or too old is
rejected like any other bot signal.
"""

from __future__ import annotations

from datetime import UTC, datetime

import jwt

from app.core.config import settings

_TYPE = "inquiry_form"


def issue_form_token() -> str:
    claims = {"token_type": _TYPE, "iat": int(datetime.now(UTC).timestamp())}
    return jwt.encode(claims, settings.jwt_secret_key.get_secret_value(), settings.jwt_algorithm)


def form_token_is_plausible(token: str | None) -> bool:
    """True when the token is genuine and its age is within [min fill time, max age]."""
    if not token:
        return False
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            options={"verify_iat": False, "require": ["iat"]},
        )
    except jwt.PyJWTError:
        return False
    if claims.get("token_type") != _TYPE:
        return False
    age = datetime.now(UTC).timestamp() - float(claims["iat"])
    return settings.inquiry_min_fill_seconds <= age <= settings.inquiry_form_token_max_age_seconds
