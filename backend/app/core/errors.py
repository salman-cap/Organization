"""Central error handling.

Every error leaves the API in one shape (plan §4.1):

    {"error": {"code": str, "message": str, "details": Any, "request_id": str | None}}

Existing code may keep raising ``fastapi.HTTPException``; the handlers below convert it.
New code should prefer ``AppError`` subclasses, which carry a stable machine-readable code.
"""

from __future__ import annotations

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_request_id

_DEFAULT_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


def code_for_status(status_code: int) -> str:
    return _DEFAULT_CODES.get(status_code, "error")


def error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": get_request_id(),
        }
    }


def error_response(
    status_code: int,
    message: str,
    *,
    code: str | None = None,
    details: Any = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=error_body(code or code_for_status(status_code), message, details),
        headers=headers,
    )


class AppError(Exception):
    """Base class for expected, client-facing errors raised by services."""

    status_code: int = 400
    code: str = "bad_request"

    def __init__(
        self,
        message: str,
        *,
        details: Any = None,
        code: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        self.headers = headers
        if code is not None:
            self.code = code


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class PermissionDeniedError(AppError):
    status_code = 403
    code = "forbidden"


class UnprocessableError(AppError):
    """Well-formed request that breaks a business rule (maps to 422, like field validation)."""

    status_code = 422
    code = "validation_error"


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"


def _validation_details(exc: RequestValidationError) -> list[dict[str, Any]]:
    # Deliberately omit Pydantic's ``input`` and ``ctx``: they can echo secrets such as
    # passwords back to the client and into logs.
    return [
        {
            "field": ".".join(str(part) for part in error.get("loc", ())),
            "message": error.get("msg", "Invalid value"),
            "type": error.get("type", "value_error"),
        }
        for error in exc.errors()
    ]


# Starlette types every handler as (Request, Exception); registration below guarantees the
# concrete exception type, so ``cast`` is only a type-checker hint.
async def _handle_app_error(_: Request, error: Exception) -> JSONResponse:
    exc = cast(AppError, error)
    return error_response(
        exc.status_code, exc.message, code=exc.code, details=exc.details, headers=exc.headers
    )


async def _handle_http_exception(_: Request, error: Exception) -> JSONResponse:
    exc = cast(StarletteHTTPException, error)
    if isinstance(exc.detail, str):
        message, details = exc.detail, None
    else:
        message, details = HTTPStatus(exc.status_code).phrase, exc.detail
    return error_response(exc.status_code, message, details=details, headers=exc.headers)


async def _handle_validation_error(_: Request, error: Exception) -> JSONResponse:
    return error_response(
        422,
        "The request contains invalid fields.",
        details=_validation_details(cast(RequestValidationError, error)),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    # Unhandled exceptions are caught by RequestContextMiddleware so the 500 response
    # still carries the request ID header and the failure is logged with context.
