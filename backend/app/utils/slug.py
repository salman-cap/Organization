from __future__ import annotations

import re
import unicodedata
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

_NON_ALNUM = re.compile(r"[^a-z0-9]+")
MAX_SLUG_LENGTH = 200


def slugify(text: str, fallback: str = "item") -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = _NON_ALNUM.sub("-", folded.lower()).strip("-")[:MAX_SLUG_LENGTH].strip("-")
    return slug or fallback


def unique_slug(
    session: Session, model: Any, text: str, *, exclude_id: UUID | None = None, column: str = "slug"
) -> str:
    """``slugify(text)``, suffixed with -2, -3, ... until it is free for ``model``."""
    base = slugify(text)[: MAX_SLUG_LENGTH - 8].strip("-") or "item"
    attribute = getattr(model, column)
    statement = select(attribute).where(attribute.like(f"{base}%"))
    if exclude_id is not None:
        statement = statement.where(model.id != exclude_id)
    taken = set(session.scalars(statement))
    if base not in taken:
        return base
    counter = 2
    while f"{base}-{counter}" in taken:
        counter += 1
    return f"{base}-{counter}"
