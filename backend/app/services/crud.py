"""A small reusable CRUD core for admin resources (plan §4.4).

Resource modules declare what is specific to them (model, how to serialise, which references
to validate) and get create/update/list/delete with the shared rules: write permission rules
for published content, slug generation and uniqueness, ``updated_by`` stamping and audit.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models import User
from app.services.auth_service import _record_audit
from app.services.content_common import (
    assign,
    check_write_rules,
    delete_item,
    ensure_media_exist,
    ensure_slug_free,
)
from app.utils.slug import unique_slug

Hook = Callable[[Session, Any, dict[str, Any]], None]


@dataclass
class Crud:
    model: Any
    resource: str  # permission prefix, e.g. "product"
    label: str  # for messages, e.g. "Product"
    name_attr: str  # attribute the slug is generated from
    not_null: set[str]
    payload: Callable[[Any], dict[str, Any]]
    loaders: Sequence[Any] = ()
    media_fields: Sequence[str] = ()
    has_slug: bool = True
    # Called with (session, item_or_None, changes) before anything is written: validate
    # references and cross-entity rules here.
    validate: Hook | None = None
    # Called after changes are applied, before commit, on the in-memory item.
    finalize: Callable[[Session, Any, dict[str, Any]], None] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def load(self, session: Session, item_id: UUID) -> Any:
        item = session.scalar(
            select(self.model).where(self.model.id == item_id).options(*self.loaders)
        )
        if item is None:
            raise NotFoundError(f"{self.label} not found.")
        return item

    def get_admin(self, session: Session, item_id: UUID) -> dict[str, Any]:
        return self.payload(self.load(session, item_id))

    def list_admin(
        self,
        session: Session,
        conditions: list[Any],
        order_by: Sequence[Any],
        offset: int,
        limit: int,
    ) -> tuple[list[dict[str, Any]], int]:
        total = int(
            session.scalar(select(func.count()).select_from(self.model).where(*conditions)) or 0
        )
        items = session.scalars(
            select(self.model)
            .where(*conditions)
            .options(*self.loaders)
            .order_by(*order_by)
            .offset(offset)
            .limit(limit)
        ).all()
        return [self.payload(i) for i in items], total

    def _media_ids(self, data: dict[str, Any]) -> set[UUID]:
        return {data[f] for f in self.media_fields if data.get(f)}

    def create(
        self, session: Session, data: dict[str, Any], *, actor: User, request: Request
    ) -> dict[str, Any]:
        check_write_rules(None, data, actor, self.resource)
        ensure_media_exist(session, self._media_ids(data))
        if self.validate:
            self.validate(session, None, data)
        values = dict(data)
        if self.has_slug:
            slug = values.pop("slug", None)
            if slug:
                ensure_slug_free(session, self.model, slug, None)
            values["slug"] = slug or unique_slug(session, self.model, values[self.name_attr])
        item = self.model(**values)
        if hasattr(item, "created_by"):
            item.created_by = item.updated_by = actor.id
        if self.finalize:
            self.finalize(session, item, data)
        session.add(item)
        session.flush()
        self._audit(session, "create", item, actor, request, {"slug": getattr(item, "slug", None)})
        session.commit()
        return self.payload(self.load(session, item.id))

    def update(
        self,
        session: Session,
        item_id: UUID,
        data: dict[str, Any],
        *,
        actor: User,
        request: Request,
    ) -> dict[str, Any]:
        item = self.load(session, item_id)
        check_write_rules(item, data, actor, self.resource)
        ensure_media_exist(session, self._media_ids(data))
        if data.get("slug"):
            ensure_slug_free(session, self.model, data["slug"], item.id)
        if self.validate:
            self.validate(session, item, data)
        assign(item, data, skip_none=self.not_null)
        if hasattr(item, "updated_by"):
            item.updated_by = actor.id
        if self.finalize:
            self.finalize(session, item, data)
        self._audit(session, "update", item, actor, request, {"fields": sorted(data)})
        session.commit()
        return self.payload(self.load(session, item.id))

    def delete(self, session: Session, item_id: UUID, *, actor: User, request: Request) -> None:
        item = self.load(session, item_id)
        delete_item(
            session,
            item,
            entity_type=self.resource,
            actor=actor,
            request=request,
            label=self.label.lower(),
        )

    def _audit(
        self,
        session: Session,
        action: str,
        item: Any,
        actor: User,
        request: Request,
        metadata: dict[str, Any],
    ) -> None:
        _record_audit(
            session,
            action=f"{self.resource}.{action}",
            actor_id=actor.id,
            entity_type=self.resource,
            entity_id=item.id,
            request=request,
            metadata=metadata,
        )
