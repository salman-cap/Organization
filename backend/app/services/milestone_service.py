"""Public progress milestones owned by a project or a product."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models import Milestone, Product, Project, User
from app.services.content_common import ensure_editable


def _payload(rows: list[Milestone]) -> list[dict[str, Any]]:
    return [
        {"id": str(m.id), "title": m.title, "state": m.state, "is_public": m.is_public}
        for m in rows
    ]


def _owner(session: Session, kind: str, owner_id: UUID) -> Any:
    model = Project if kind == "project" else Product
    owner = session.get(model, owner_id)
    if owner is None:
        raise NotFoundError(f"{kind.capitalize()} not found.")
    return owner


def _column(kind: str) -> Any:
    return Milestone.project_id if kind == "project" else Milestone.product_id


def list_milestones(session: Session, kind: str, owner_id: UUID) -> list[dict[str, Any]]:
    _owner(session, kind, owner_id)
    rows = session.scalars(
        select(Milestone).where(_column(kind) == owner_id).order_by(Milestone.sort_order)
    ).all()
    return _payload(list(rows))


def replace_milestones(
    session: Session, kind: str, owner_id: UUID, items: list[Any], *, actor: User
) -> list[dict[str, Any]]:
    owner = _owner(session, kind, owner_id)
    ensure_editable(owner, actor, kind)
    session.execute(delete(Milestone).where(_column(kind) == owner_id))
    rows = [
        Milestone(
            **{f"{kind}_id": owner_id},
            title=m.title,
            state=m.state,
            is_public=m.is_public,
            sort_order=index,
        )
        for index, m in enumerate(items)
    ]
    session.add_all(rows)
    owner.updated_by = actor.id
    session.commit()
    return _payload(rows)
