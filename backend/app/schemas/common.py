"""Response envelopes shared by every endpoint (plan §4.1).

Success:  {"data": ...}
Lists:    {"data": [...], "meta": {"page", "page_size", "total", "total_pages"}}
Errors:   {"error": {"code", "message", "details", "request_id"}}
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class PageMeta(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int


class DataResponse(BaseModel, Generic[T]):
    model_config = ConfigDict(from_attributes=True)

    data: T


class ListResponse(BaseModel, Generic[T]):
    model_config = ConfigDict(from_attributes=True)

    data: list[T]
    meta: PageMeta


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any = None
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


def envelope(data: Any) -> dict[str, Any]:
    """Wrap a single object for endpoints that return plain dicts."""
    return {"data": data}
