"""Helpers to compare the database schema revision with the code's Alembic head."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import Column, DefaultClause, inspect, text
from sqlalchemy.engine import Connection

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"


def alembic_config() -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


@lru_cache(maxsize=1)
def expected_heads() -> frozenset[str]:
    """Head revision(s) shipped with this build; read once from the migration scripts."""
    return frozenset(ScriptDirectory.from_config(alembic_config()).get_heads())


def current_revisions(connection: Connection) -> frozenset[str]:
    if not inspect(connection).has_table("alembic_version"):
        return frozenset()
    rows = connection.execute(text("SELECT version_num FROM alembic_version"))
    return frozenset(row[0] for row in rows)


def is_at_head(connection: Connection) -> bool:
    return current_revisions(connection) == expected_heads()


def compare_server_default(
    context: Any,
    inspected_column: Any,
    metadata_column: Column[Any],
    inspected_default: str | None,
    metadata_default: Any,
    rendered_metadata_default: str | None,
) -> bool | None:
    """Alembic hook: treat a model ``FetchedValue()`` as "defined by the migration".

    Models declare database-generated defaults (e.g. ``gen_random_uuid()``) as
    ``FetchedValue()`` so SQLite test schemas still build; the real expression lives in the
    migration. Returning ``False`` means "no difference"; ``None`` defers to Alembic.
    """
    server_default = metadata_column.server_default
    if server_default is not None and not isinstance(server_default, DefaultClause):
        return False
    return None


MIGRATION_COMPARE_OPTIONS: dict[str, Any] = {
    "compare_type": True,
    "compare_server_default": compare_server_default,
}


def run_alembic(connection: Connection, action: str, revision: str) -> None:
    """Run ``alembic upgrade|downgrade <revision>`` on an existing connection."""
    if action not in {"upgrade", "downgrade"}:
        raise ValueError(f"Unsupported Alembic action: {action}")
    config = alembic_config()
    config.attributes["connection"] = connection
    getattr(command, action)(config, revision)
