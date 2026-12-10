from __future__ import annotations

import secrets

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import settings
from app.core.errors import error_response

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class CsrfOriginMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if request.method not in UNSAFE_METHODS:
            return await call_next(request)

        origin = request.headers.get("origin")
        if origin is not None and origin not in settings.allowed_origins:
            return error_response(403, "Request origin is not allowed.", code="origin_not_allowed")

        cookie_auth_present = (
            settings.cookie_access_name in request.cookies
            or settings.cookie_refresh_name in request.cookies
        )
        if cookie_auth_present:
            csrf_cookie = request.cookies.get(settings.cookie_csrf_name)
            csrf_header = request.headers.get("x-csrf-token")
            if (
                origin not in settings.allowed_origins
                or not csrf_cookie
                or not csrf_header
                or not secrets.compare_digest(csrf_cookie, csrf_header)
            ):
                return error_response(403, "CSRF validation failed.", code="csrf_failed")

        return await call_next(request)
