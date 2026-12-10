"""Testimonials (approval + consent required) and team members."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, UnprocessableError
from app.models import Project, TeamMember, Testimonial, User
from app.repositories.public_scope import public_scope
from app.services.auth_service import _record_audit
from app.services.content_common import MediaLookup, admin_columns, like_pattern
from app.services.crud import Crud
from app.storage import StorageBackend

CONTENT_FIELDS = ("author_name", "author_role", "company", "quote", "project_id")


# ---- testimonials ----------------------------------------------------------------------------


def _validate_testimonial(session: Session, item: Testimonial | None, data: dict[str, Any]) -> None:
    if data.get("project_id") and session.get(Project, data["project_id"]) is None:
        raise UnprocessableError("Project does not exist.", details={"field": "project_id"})
    if item is not None and item.is_approved:
        # Approval covers the exact words the client consented to; changing them voids it.
        if any(f in data and data[f] != getattr(item, f) for f in CONTENT_FIELDS):
            item.is_approved = False
            item.approved_by = None
            item.approved_at = None


testimonials = Crud(
    model=Testimonial,
    resource="testimonial",
    label="Testimonial",
    name_attr="author_name",
    not_null={"author_name", "quote", "visibility", "sort_order"},
    payload=admin_columns,
    has_slug=False,
    validate=_validate_testimonial,
)


def require_approved(session: Session, item: Testimonial) -> None:
    if not item.is_approved:
        raise ConflictError(
            "A testimonial must be approved (with client consent) before it is published."
        )


def list_testimonials(
    session: Session,
    *,
    q: str | None,
    state: str | None,
    approved: bool | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    conditions: list[Any] = []
    if q:
        conditions.append(Testimonial.author_name.ilike(like_pattern(q), escape="\\"))
    if state:
        conditions.append(Testimonial.publication_state == state)
    if approved is not None:
        conditions.append(Testimonial.is_approved.is_(approved))
    return testimonials.list_admin(
        session, conditions, [Testimonial.sort_order, Testimonial.created_at.desc()], offset, limit
    )


def approve(
    session: Session, item_id: UUID, consent_note: str, *, actor: User, request: Request
) -> dict[str, Any]:
    item = testimonials.load(session, item_id)
    item.is_approved = True
    item.approved_by = actor.id
    item.approved_at = datetime.now(UTC)
    item.consent_note = consent_note
    _record_audit(
        session,
        action="testimonial.approve",
        actor_id=actor.id,
        entity_type="testimonial",
        entity_id=item.id,
        request=request,
    )
    session.commit()
    return testimonials.get_admin(session, item_id)


def unapprove(session: Session, item_id: UUID, *, actor: User, request: Request) -> dict[str, Any]:
    item = testimonials.load(session, item_id)
    item.is_approved = False
    item.approved_by = None
    item.approved_at = None
    _record_audit(
        session,
        action="testimonial.unapprove",
        actor_id=actor.id,
        entity_type="testimonial",
        entity_id=item.id,
        request=request,
    )
    session.commit()
    return testimonials.get_admin(session, item_id)


def list_public_testimonials(session: Session, storage: StorageBackend) -> list[dict[str, Any]]:
    items = list(
        session.scalars(
            select(Testimonial)
            .where(public_scope(Testimonial), Testimonial.is_approved.is_(True))
            .order_by(Testimonial.sort_order, Testimonial.created_at.desc())
        ).all()
    )
    projects = {
        p.id: p
        for p in session.scalars(
            select(Project).where(
                Project.id.in_({t.project_id for t in items if t.project_id}),
                public_scope(Project),
            )
        )
    }
    media = MediaLookup(session, storage, {p.thumbnail_media_id for p in projects.values()})
    return [
        {
            "author_name": t.author_name,
            "author_role": t.author_role,
            "company": t.company,
            "quote": t.quote,
            # Only a public project is named; the testimonial itself stays visible without it.
            "project": (
                {
                    "slug": projects[t.project_id].slug,
                    "name": projects[t.project_id].name,
                    "short_description": projects[t.project_id].short_description,
                    "thumbnail": media.out(projects[t.project_id].thumbnail_media_id),
                }
                if t.project_id in projects
                else None
            ),
        }
        for t in items
    ]


# ---- team ------------------------------------------------------------------------------------

team = Crud(
    model=TeamMember,
    resource="team",
    label="Team member",
    name_attr="name",
    not_null={"name", "role_title", "sort_order", "is_published"},
    payload=admin_columns,
    media_fields=("photo_media_id",),
    has_slug=False,
)


def list_team(
    session: Session, *, q: str | None, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    conditions: list[Any] = []
    if q:
        conditions.append(TeamMember.name.ilike(like_pattern(q), escape="\\"))
    return team.list_admin(
        session, conditions, [TeamMember.sort_order, TeamMember.name, TeamMember.id], offset, limit
    )


def list_public_team(session: Session, storage: StorageBackend) -> list[dict[str, Any]]:
    members = list(
        session.scalars(
            select(TeamMember)
            .where(TeamMember.is_published.is_(True))
            .order_by(TeamMember.sort_order, TeamMember.name, TeamMember.id)
        ).all()
    )
    media = MediaLookup(session, storage, {m.photo_media_id for m in members})
    return [
        {
            "name": m.name,
            "role_title": m.role_title,
            "bio": m.bio,
            "photo": media.out(m.photo_media_id),
        }
        for m in members
    ]
