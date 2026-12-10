"""Request ID, access log and last-resort error handling (pure ASGI middleware).

This is the outermost application middleware, so:
- every response, including CSRF rejections and 500s, carries ``X-Request-ID``;
- every log line emitted while handling the request carries the same ID;
- an unhandled exception is logged once with its traceback and returned to the client
  as a generic error envelope, never as a stack trace.
"""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response
from app.core.logging import request_id_ctx

REQUEST_ID_HEADER = "X-Request-ID"
# Accept a caller-supplied ID (e.g. from a reverse proxy) only if it is short and safe to
# write into logs; otherwise generate one. Prevents log injection via the header.
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

access_logger = logging.getLogger("savexa.access")
error_logger = logging.getLogger("savexa.error")


def _incoming_request_id(scope: Scope) -> str | None:
    for name, value in scope.get("headers", []):
        if name == b"x-request-id":
            candidate = value.decode("latin-1")
            return candidate if _SAFE_REQUEST_ID.match(candidate) else None
    return None


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _incoming_request_id(scope) or uuid.uuid4().hex
        token = request_id_ctx.set(request_id)
        started = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            error_logger.exception("Unhandled exception while processing request")
            if response_started:
                # Headers are already on the wire; nothing safe left to send.
                raise
            response = error_response(500, "An unexpected error occurred.")
            await response(scope, receive, send_with_request_id)
        finally:
            access_logger.info(
                "%s %s %s",
                scope["method"],
                scope["path"],
                status_code,
                extra={
                    "method": scope["method"],
                    # Path only: query strings may carry tokens and are not logged.
                    "path": scope["path"],
                    "status": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            request_id_ctx.reset(token)
