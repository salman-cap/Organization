"""Cap request bodies before anything buffers or spools them (plan §6, BE-10).

``Content-Length`` rejects honest oversized requests immediately; counting the received bytes
also covers chunked requests that declare no length.
"""

from __future__ import annotations

from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.errors import error_response

_MULTIPART_OVERHEAD = 64 * 1024
_MESSAGE = "The request body is too large."


class BodySizeLimitMiddleware:
    def __init__(self, app: ASGIApp, *, app_settings: Settings) -> None:
        self.app = app
        self.settings = app_settings

    def _limit(self, path: str) -> int:
        prefix = self.settings.api_v1_prefix
        if path.startswith(f"{prefix}/admin/media"):
            return self.settings.max_upload_bytes + _MULTIPART_OVERHEAD
        if path.startswith(f"{prefix}/public/inquiries"):
            return self.settings.inquiry_max_attachment_bytes + _MULTIPART_OVERHEAD
        return self.settings.max_request_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self._limit(scope["path"])
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            response = error_response(413, _MESSAGE, code="payload_too_large")
            await response(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    # FastAPI re-raises HTTPException from body parsing, so this becomes a 413.
                    raise HTTPException(413, _MESSAGE)
            return message

        await self.app(scope, limited_receive, send)
