"""Add a fixed session-family expiry for refresh rotation."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_auth_hardening"
down_revision: str | None = "0003_audit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "refresh_tokens",
        sa.Column("family_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE refresh_tokens "
        "SET family_expires_at = expires_at, family_id = COALESCE(family_id, id) "
        "WHERE family_expires_at IS NULL OR family_id IS NULL"
    )
    op.alter_column("refresh_tokens", "family_expires_at", nullable=False)
    op.alter_column("refresh_tokens", "family_id", nullable=False)


def downgrade() -> None:
    op.alter_column("refresh_tokens", "family_id", nullable=True)
    op.drop_column("refresh_tokens", "family_expires_at")
