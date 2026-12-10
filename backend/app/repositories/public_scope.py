"""The single public-exposure rule (plan §3.4).

Every public query for publishable content goes through :func:`public_scope`; nothing else
may decide what is public. Keeping it in one place is what makes the leak-canary test
meaningful.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, and_


def public_scope(model: Any) -> ColumnElement[bool]:
    """``published AND public AND published_at <= now`` for a content model.

    "now" is the application clock (the same clock that stamps ``published_at``), passed as a
    bound value. SQL ``now()`` would be frozen at the start of the surrounding transaction on
    PostgreSQL, which hides items published moments earlier inside one transaction.
    """
    return and_(
        model.publication_state == "published",
        model.visibility == "public",
        model.published_at.is_not(None),
        model.published_at <= datetime.now(UTC),
    )


def is_public(item: Any, *, now: datetime | None = None) -> bool:
    """Python mirror of :func:`public_scope` for already-loaded rows (tests/serializers)."""
    current = now or datetime.now(UTC)
    published_at = item.published_at
    if published_at is not None and published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=UTC)
    return bool(
        item.publication_state == "published"
        and item.visibility == "public"
        and published_at is not None
        and published_at <= current
    )
