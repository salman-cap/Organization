"""Audit log viewer and CSV export; there are deliberately no write routes (plan BE-8)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.models.auth import User
from app.schemas import responses as out
from app.services import audit_service
from app.services.audit_service import AuditFilters
from app.utils.pagination import Pagination, paginated

router = APIRouter(prefix="/admin/audit-logs", tags=["admin-audit"])


def audit_filters(
    action: Annotated[str | None, Query(max_length=120)] = None,
    actor_id: UUID | None = None,
    entity_type: Annotated[str | None, Query(max_length=120)] = None,
    entity_id: UUID | None = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
) -> AuditFilters:
    return AuditFilters(action, actor_id, entity_type, entity_id, from_, to)


Filters = Annotated[AuditFilters, Depends(audit_filters)]


@router.get(
    "",
    dependencies=[Depends(require_permission("audit:read"))],
    response_model=out.page(out.AuditEntry),
)
def list_audit_logs(
    pagination: Pagination,
    filters: Filters,
    session: Session = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    items, total = audit_service.list_entries(
        session, filters, offset=pagination.offset, limit=pagination.limit
    )
    return paginated(items, total, pagination)


@router.get("/export")
def export_audit_logs(
    request: Request,
    filters: Filters,
    actor: User = Depends(require_permission("audit:read")),  # noqa: B008
    session: Session = Depends(get_db),  # noqa: B008
) -> Response:
    text, truncated = audit_service.export_csv(session, filters, actor=actor, request=request)
    return Response(
        text,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="audit-log.csv"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Export-Truncated": "true" if truncated else "false",
        },
    )
