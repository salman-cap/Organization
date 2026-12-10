"""Column types shared by several models."""

from __future__ import annotations

from sqlalchemy import Text
from sqlalchemy.dialects.postgresql import TSVECTOR

# Full-text search document (PostgreSQL ``tsvector``). SQLite, used only for fast
# model-level tests, stores it as plain text and never evaluates it.
SEARCH_TYPE = TSVECTOR().with_variant(Text(), "sqlite")
