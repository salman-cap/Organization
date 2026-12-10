"""Content workflow engine (plan §3.5).

draft --submit--> in_review --publish--> published --archive--> archived
  ^                  |                      |
  +-----reject-------+                      +--unpublish--> draft

Admins may also publish straight from draft (they hold the publish permission, so a second
reviewer adds nothing), archive from any live state, and restore an archived item with
``unpublish``. Who may perform each action is enforced by the route's permission; this module
enforces *which states* each action applies to and stamps ``published_at`` / ``published_by``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError
from app.models import User
from app.services.auth_service import _record_audit


@dataclass(frozen=True)
class Transition:
    sources: frozenset[str]
    target: str


TRANSITIONS: dict[str, Transition] = {
    "submit": Transition(frozenset({"draft"}), "in_review"),
    "reject": Transition(frozenset({"in_review"}), "draft"),
    "publish": Transition(frozenset({"draft", "in_review"}), "published"),
    "unpublish": Transition(frozenset({"published", "archived"}), "draft"),
    "archive": Transition(frozenset({"draft", "in_review", "published"}), "archived"),
}


class PublishIncompleteError(AppError):
    status_code = 422
    code = "publish_incomplete"


def apply_transition(
    session: Session,
    item: Any,
    action: str,
    *,
    actor: User,
    request: Request,
    entity_type: str,
    completeness: Callable[[Any], list[str]] | None = None,
    published_at: datetime | None = None,
    before_publish: Callable[[Session, Any], None] | None = None,
) -> Any:
    transition = TRANSITIONS[action]
    if item.publication_state not in transition.sources:
        raise ConflictError(
            f"Cannot {action} content that is {item.publication_state}.",
            details={"state": item.publication_state, "action": action},
        )
    if action == "publish":
        problems = completeness(item) if completeness else []
        if problems:
            raise PublishIncompleteError(
                "The content is not complete enough to publish.", details={"missing": problems}
            )
        if before_publish is not None:
            before_publish(session, item)  # may raise, e.g. a 409 for a private linked entity
        item.published_at = published_at or item.published_at or datetime.now(UTC)
        item.published_by = actor.id
    previous = item.publication_state
    item.publication_state = transition.target
    item.updated_by = actor.id
    _record_audit(
        session,
        action=f"{entity_type}.{action}",
        actor_id=actor.id,
        entity_type=entity_type,
        entity_id=item.id,
        request=request,
        metadata={"from": previous, "to": transition.target},
    )
    session.commit()
    return item
