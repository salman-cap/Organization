"""Security headers on every response (plan §6). Pure ASGI so it also covers error responses."""

from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_ALWAYS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "X-Frame-Options": "DENY",
}
_CSP = "default-src 'none'; frame-ancestors 'none'"
_HSTS = "max-age=31536000; includeSubDomains"
_DOCS_PATHS = ("/docs", "/redoc")  # development only; they load assets from a CDN


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, *, hsts: bool, private_prefixes: tuple[str, ...]) -> None:
        self.app = app
        self.hsts = hsts
        self.private_prefixes = private_prefixes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in _ALWAYS.items():
                    headers.setdefault(name, value)
                if not path.startswith(_DOCS_PATHS):
                    # A route may set a stricter policy (sandboxed SVG); keep it.
                    headers.setdefault("Content-Security-Policy", _CSP)
                if self.hsts:
                    headers.setdefault("Strict-Transport-Security", _HSTS)
                if path.startswith(self.private_prefixes):
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await self.app(scope, receive, send_with_headers)
