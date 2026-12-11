"""Admin dashboard numbers (plan BE-8). Each widget is a single aggregate query."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from app.core.constants import INQUIRY_STATUSES
from app.models import AuditLog, Inquiry, Product, Project, User

# "Pending" = picked up but not finished. "new" is counted separately.
PENDING_STATUSES = ("reviewed", "contacted", "proposal_sent", "in_discussion")
# Activity anyone with dashboard:read may see. Inquiry, user, auth and settings events are
# only shown to holders of audit:read.
CONTENT_ENTITIES = (
    "project",
    "case_study",
    "case_study_result",
    "service",
    "product",
    "update",
    "blog_post",
    "testimonial",
    "team",
    "technology",
    "media_asset",
)


def summary(session: Session, *, include_inquiries: bool) -> dict[str, Any]:
    total, completed, active = session.execute(
        select(
            func.count(),
            func.count().filter(Project.lifecycle_status == "completed"),
            func.count().filter(Project.lifecycle_status == "in_progress"),
        ).select_from(Project)
    ).one()
    published_products = session.scalar(
        select(func.count()).select_from(Product).where(Product.publication_state == "published")
    )
    new: int | None = None
    pending: int | None = None
    if include_inquiries:
        new, pending = session.execute(
            select(
                func.count().filter(Inquiry.status == "new"),
                func.count().filter(Inquiry.status.in_(PENDING_STATUSES)),
            ).select_from(Inquiry)
        ).one()
    return {
        "total_projects": total,
        "completed_projects": completed,
        "active_projects": active,
        "published_products": published_products or 0,
        "new_inquiries": new,
        "pending_inquiries": pending,
    }


def pipeline(session: Session) -> list[dict[str, Any]]:
    counts = {
        status: count
        for status, count in session.execute(
            select(Inquiry.status, func.count()).group_by(Inquiry.status)
        ).tuples()
    }
    return [{"status": s, "count": counts.get(s, 0)} for s in INQUIRY_STATUSES]


def inquiries_timeseries(
    session: Session, *, months: int, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Inquiries per UTC calendar month, oldest first, zero-filled, ending this month."""
    now = now or datetime.now(UTC)
    last = now.year * 12 + now.month - 1
    keys = [divmod(i, 12) for i in range(last - months + 1, last + 1)]
    start = datetime(keys[0][0], keys[0][1] + 1, 1, tzinfo=UTC)

    created: Any = Inquiry.created_at
    if session.get_bind().dialect.name == "postgresql":
        created = func.timezone("UTC", Inquiry.created_at)
    year = extract("year", created)
    month = extract("month", created)
    counts = {
        (int(y), int(m)): n
        for y, m, n in session.execute(
            select(year, month, func.count())
            .where(Inquiry.created_at >= start)
            .group_by(year, month)
        ).tuples()
    }
    return [{"month": f"{y:04d}-{m + 1:02d}", "count": counts.get((y, m + 1), 0)} for y, m in keys]


def recent_activity(session: Session, *, limit: int, full: bool) -> list[dict[str, Any]]:
    """Latest audited actions, without IP addresses or metadata."""
    statement = (
        select(AuditLog, User.full_name)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id)
        .limit(limit)
    )
    if not full:
        statement = statement.where(AuditLog.entity_type.in_(CONTENT_ENTITIES))
    return [
        {
            "action": log.action,
            "entity_type": log.entity_type,
            "entity_id": str(log.entity_id) if log.entity_id else None,
            "actor_name": name,
            "created_at": log.created_at,
        }
        for log, name in session.execute(statement).tuples()
    ]
