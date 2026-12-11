"""Generous per-IP limit on every anonymous read (plan BE-9). Writes have their own, strict
limits (see the inquiry routes and the login limiter).

Per process (decision D6: no Redis). Behind a reverse proxy, run uvicorn with
``--proxy-headers`` and a correct ``--forwarded-allow-ips``, or every visitor shares one bucket.
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import Settings
from app.core.errors import error_response
from app.core.rate_limit import public_read_limiter
from app.utils.net import client_ip


class PublicReadRateLimitMiddleware:
    def __init__(self, app: ASGIApp, *, app_settings: Settings) -> None:
        self.app = app
        self.settings = app_settings
        prefix = f"{app_settings.api_v1_prefix}/public/"
        self.prefix = prefix
        # Immutable, content-addressed files and health probes are not worth limiting.
        self.exempt = (f"{prefix}media/", f"{prefix}health")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] in ("GET", "HEAD")
            and scope["path"].startswith(self.prefix)
            and not scope["path"].startswith(self.exempt)
        ):
            limit = self.settings.public_read_limit_per_minute
            ip = client_ip(Request(scope)) or "unknown"
            if (
                limit
                and ip not in self.settings.rate_limit_exempt_ips
                and not public_read_limiter.hit(ip, limit=limit, window_seconds=60)
            ):
                response = error_response(
                    429,
                    "Too many requests. Please try again later.",
                    code="rate_limited",
                    headers={"Retry-After": "60"},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
