"""Admin dashboard widgets (plan BE-8)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.models.auth import User
from app.schemas import responses as out
from app.services import dashboard_service
from app.services.auth_service import permission_keys

router = APIRouter(prefix="/admin/dashboard", tags=["admin-dashboard"])


@router.get("/summary", response_model=out.one(out.DashboardSummary))
def summary(
    user: User = Depends(require_permission("dashboard:read")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    # Inquiry figures are null for roles that may not read inquiries (Editor).
    include = "inquiry:read" in permission_keys(user)
    return {"data": dashboard_service.summary(session, include_inquiries=include)}


@router.get(
    "/inquiries-timeseries",
    dependencies=[Depends(require_permission("inquiry:read"))],
    response_model=out.many(out.MonthCount),
)
def inquiries_timeseries(
    months: Annotated[int, Query(ge=1, le=24)] = 12,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return {"data": dashboard_service.inquiries_timeseries(session, months=months)}


@router.get(
    "/pipeline",
    dependencies=[Depends(require_permission("inquiry:read"))],
    response_model=out.many(out.PipelineStage),
)
def pipeline(session: Session = Depends(get_db)) -> dict[str, Any]:  # noqa: B008
    return {"data": dashboard_service.pipeline(session)}


@router.get("/recent-activity", response_model=out.many(out.ActivityEntry))
def recent_activity(
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    user: User = Depends(require_permission("dashboard:read")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    full = "audit:read" in permission_keys(user)
    return {"data": dashboard_service.recent_activity(session, limit=limit, full=full)}
