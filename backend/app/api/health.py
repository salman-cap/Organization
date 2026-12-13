"""Liveness and readiness probes (plan §4.2).

``/health``        — the process is up. Never touches the database.
``/health/ready``  — the database is reachable and its schema is at the Alembic head.
                     Used by Docker/orchestrators before routing traffic.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.errors import error_response
from app.db.migrations import is_at_head
from app.schemas import responses as out
from app.schemas.common import ErrorResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


@router.get("/health", response_model=out.one(out.HealthStatus))
def health() -> dict[str, Any]:
    return {"data": {"status": "ok"}}


@router.get(
    "/health/ready",
    response_model=out.one(out.ReadyStatus),
    responses={503: {"model": ErrorResponse, "description": "Not ready"}},
)
def health_ready(session: Session = Depends(get_db)) -> Any:  # noqa: B008
    checks: dict[str, str] = {"database": "unavailable", "migrations": "unknown"}
    try:
        connection = session.connection()
        connection.execute(text("SELECT 1"))
        checks["database"] = "ok"
        checks["migrations"] = "ok" if is_at_head(connection) else "pending"
    except Exception:
        # Connection errors can include hostnames and credentials; log them, don't return them.
        logger.exception("Readiness check failed")

    if all(value == "ok" for value in checks.values()):
        return {"data": {"status": "ready", "checks": checks}}
    response: JSONResponse = error_response(
        503, "Service is not ready.", details={"checks": checks}
    )
    return response
