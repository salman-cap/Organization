"""Cacheable JSON responses for public GETs (plan §4.1): ETag + short shared cache."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.schemas.common import DataResponse, ListResponse

CACHE_CONTROL = "public, max-age=60, stale-while-revalidate=300"


def public_response(
    request: Request,
    model: Any,
    data: Any,
    meta: dict[str, Any] | None = None,
) -> Response:
    """Validate ``data`` through the public response model (dropping anything undeclared),
    then answer with an ETag and honour ``If-None-Match``."""
    if meta is not None:
        envelope: BaseModel = ListResponse[model].model_validate({"data": data, "meta": meta})
    else:
        envelope = DataResponse[model].model_validate({"data": data})
    payload = envelope.model_dump(mode="json")
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    etag = f'W/"{hashlib.sha256(body.encode()).hexdigest()[:32]}"'
    headers = {"ETag": etag, "Cache-Control": CACHE_CONTROL}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return JSONResponse(payload, headers=headers)


def preview_response(model: Any, data: Any) -> Response:
    payload = DataResponse[model].model_validate({"data": data}).model_dump(mode="json")
    return JSONResponse(
        payload, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"}
    )
