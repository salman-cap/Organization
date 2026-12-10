"""Generate backend/docs/database-schema.md from the SQLAlchemy metadata."""

from pathlib import Path

from sqlalchemy import CheckConstraint, DefaultClause
from sqlalchemy.dialects.postgresql.base import PGDialect

from app.models import Base

OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "database-schema.md"
DIALECT = PGDialect()  # type: ignore[no-untyped-call]  # SQLAlchemy stub gap


def render_schema() -> str:
    lines = [
        "# Database schema",
        "",
        "Generated from the SQLAlchemy model metadata. Re-run "
        "`python -m scripts.generate_schema_docs` after model changes.",
        "",
        "The complete BE-2 schema: identity, taxonomy, shared media/settings, "
        "append-only audit records, public content (projects, case studies, services, "
        "products, updates, blog, testimonials, team) and private inquiries.",
        "",
    ]
    for table in sorted(Base.metadata.sorted_tables, key=lambda item: item.name):
        lines.extend(
            [
                f"## `{table.name}`",
                "",
                "| Column | Type | Constraints / defaults |",
                "|---|---|---|",
            ]
        )
        for column in table.columns:
            details = []
            if column.primary_key:
                details.append("PK")
            if column.unique:
                details.append("unique")
            if not column.nullable:
                details.append("NOT NULL")
            if isinstance(column.server_default, DefaultClause):
                details.append(f"default `{column.server_default.arg}`")
            elif column.server_default is not None:
                details.append("database-generated")
            elif column.default is not None:
                details.append("application default")
            lines.append(
                f"| `{column.name}` | `{column.type.compile(dialect=DIALECT)}` | "
                f"{', '.join(details) or '-'} |"
            )
        checks = [
            constraint
            for constraint in table.constraints
            if isinstance(constraint, CheckConstraint)
        ]
        if checks:
            lines.extend(["", "Checks:"])
            lines.extend(f"- `{check.name or 'unnamed'}`: `{check.sqltext}`" for check in checks)
        indexes = sorted(index.name for index in table.indexes if index.name)
        if indexes:
            lines.extend(["", f"Indexes: {', '.join(f'`{name}`' for name in indexes)}."])
        lines.append("")
    lines.extend(
        [
            "## Operational notes",
            "",
            "- UUID identifiers use `uuid.uuid4()` in the ORM and "
            "`gen_random_uuid()` in PostgreSQL migrations.",
            "- Timestamps are timezone-aware; `updated_at` is maintained by SQLAlchemy on update.",
            "- PostgreSQL uses `CITEXT`, `INET`, and `JSONB`; SQLite type variants "
            "are available for isolated model tests.",
            "- Migration `0003_audit` adds a PostgreSQL trigger rejecting "
            "`UPDATE` and `DELETE` on `audit_logs`.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    OUTPUT.write_text(render_schema(), encoding="utf-8")
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()

