from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Computed, DateTime, func
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


@compiles(Computed, "sqlite")
def _plain_column_on_sqlite(element: Computed, compiler: Any, **kwargs: Any) -> str:
    """Emit generated (full-text search) columns as plain columns on SQLite.

    The ``search`` columns are PostgreSQL ``tsvector`` expressions that SQLite cannot
    evaluate. The SQLite fallback used by the fast tests only needs the tables to exist;
    anything exercising full-text search runs on PostgreSQL.
    """
    return ""


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
