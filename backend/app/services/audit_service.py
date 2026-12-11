"""Read-only audit log viewer and CSV export (plan BE-8)."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, User
from app.services.auth_service import _record_audit

EXPORT_LIMIT = 10_000
CSV_COLUMNS = (
    "created_at",
    "actor_email",
    "action",
    "entity_type",
    "entity_id",
    "ip",
    "user_agent",
    "metadata",
)


@dataclass(frozen=True)
class AuditFilters:
    action: str | None = None  # exact, "auth." prefix or ".publish" suffix
    actor_id: UUID | None = None
    entity_type: str | None = None
    entity_id: UUID | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None


def _filtered(filters: AuditFilters) -> Select[tuple[AuditLog, str, str]]:
    statement = select(AuditLog, User.full_name, User.email).outerjoin(
        User, User.id == AuditLog.actor_id
    )
    action = filters.action
    if action:
        if action.endswith("."):
            statement = statement.where(AuditLog.action.startswith(action, autoescape=True))
        elif action.startswith("."):
            statement = statement.where(AuditLog.action.endswith(action, autoescape=True))
        else:
            statement = statement.where(AuditLog.action == action)
    if filters.actor_id:
        statement = statement.where(AuditLog.actor_id == filters.actor_id)
    if filters.entity_type:
        statement = statement.where(AuditLog.entity_type == filters.entity_type)
    if filters.entity_id:
        statement = statement.where(AuditLog.entity_id == filters.entity_id)
    if filters.created_from:
        statement = statement.where(AuditLog.created_at >= filters.created_from)
    if filters.created_to:
        statement = statement.where(AuditLog.created_at <= filters.created_to)
    return statement


def _entry(log: AuditLog, name: str | None, email: str | None) -> dict[str, Any]:
    return {
        "id": str(log.id),
        "created_at": log.created_at,
        "actor": (
            {"id": str(log.actor_id), "full_name": name, "email": email} if log.actor_id else None
        ),
        "action": log.action,
        "entity_type": log.entity_type,
        "entity_id": str(log.entity_id) if log.entity_id else None,
        "metadata": log.metadata_json,
        "ip": str(log.ip) if log.ip else None,
        "user_agent": log.user_agent,
    }


def _ordered(filters: AuditFilters) -> Select[tuple[AuditLog, str, str]]:
    return _filtered(filters).order_by(AuditLog.created_at.desc(), AuditLog.id)


def list_entries(
    session: Session, filters: AuditFilters, *, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    total = int(
        session.scalar(select(func.count()).select_from(_filtered(filters).subquery())) or 0
    )
    rows = session.execute(_ordered(filters).offset(offset).limit(limit)).tuples()
    return [_entry(*row) for row in rows], total


def _safe_cell(value: object) -> str:
    """Neutralise spreadsheet formula injection (user agents and names are attacker-supplied)."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def export_csv(
    session: Session, filters: AuditFilters, *, actor: User, request: Request
) -> tuple[str, bool]:
    """Newest ``EXPORT_LIMIT`` matching rows as CSV; returns (text, truncated).

    The export is itself audited.
    """
    rows = session.execute(_ordered(filters).limit(EXPORT_LIMIT + 1)).tuples().all()
    truncated = len(rows) > EXPORT_LIMIT
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    for log, _name, email in rows[:EXPORT_LIMIT]:
        writer.writerow(
            _safe_cell(v)
            for v in (
                log.created_at.isoformat(),
                email,
                log.action,
                log.entity_type,
                log.entity_id,
                log.ip,
                log.user_agent,
                json.dumps(log.metadata_json, sort_keys=True) if log.metadata_json else None,
            )
        )
    _record_audit(
        session,
        action="audit.export",
        actor_id=actor.id,
        entity_type="audit_log",
        entity_id=None,
        request=request,
        metadata={"rows": min(len(rows), EXPORT_LIMIT), "action_filter": filters.action},
    )
    session.commit()
    return out.getvalue(), truncated
