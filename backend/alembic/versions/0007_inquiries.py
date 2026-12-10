"""Inquiries, notes, private attachments and status history."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007_inquiries"
down_revision: str | None = "0006_products_updates_blog"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        server_default=sa.text("gen_random_uuid()"),
        nullable=False,
    )


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


STATUSES = "'new', 'reviewed', 'contacted', 'proposal_sent', 'in_discussion', 'converted', 'closed'"


def upgrade() -> None:
    op.create_table(
        "inquiries",
        _id(),
        sa.Column("reference_code", sa.String(32), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("phone", sa.String(50), nullable=True),
        sa.Column("company", sa.String(200), nullable=True),
        sa.Column("project_type", sa.String(30), nullable=False),
        sa.Column("budget_range", sa.String(100), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("preferred_contact", sa.String(20), server_default="email", nullable=False),
        sa.Column("status", sa.String(20), server_default="new", nullable=False),
        sa.Column("assigned_to", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip_hash", sa.String(128), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.Column("spam_score", sa.Numeric(5, 2), nullable=True),
        sa.Column("source_page", sa.String(2048), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "project_type IN ('new_website', 'web_application', 'android_application', "
            "'complete_product', 'bug_fixing', 'feature_enhancement', 'monthly_maintenance', "
            "'other')",
            name="ck_inquiries_project_type",
        ),
        sa.CheckConstraint(
            "preferred_contact IN ('email', 'phone', 'whatsapp')",
            name="ck_inquiries_preferred_contact",
        ),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="ck_inquiries_status"),
        sa.CheckConstraint("length(description) >= 30", name="ck_inquiries_description_min_length"),
        sa.ForeignKeyConstraint(["assigned_to"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reference_code", name="uq_inquiries_reference_code"),
    )
    op.create_index(
        "ix_inquiries_status_created_at", "inquiries", ["status", sa.text("created_at DESC")]
    )
    op.create_index("ix_inquiries_assigned_to", "inquiries", ["assigned_to"])
    op.create_index("ix_inquiries_email_lower", "inquiries", [sa.text("lower(email)")])

    op.create_table(
        "inquiry_notes",
        _id(),
        sa.Column("inquiry_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["inquiry_id"], ["inquiries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_inquiry_notes_inquiry_id", "inquiry_notes", ["inquiry_id"])

    op.create_table(
        "inquiry_attachments",
        _id(),
        sa.Column("inquiry_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("storage_key", sa.String(512), nullable=False),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(127), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.CHAR(64), nullable=True),
        sa.Column("scan_status", sa.String(20), server_default="pending", nullable=False),
        *_timestamps(),
        sa.CheckConstraint("size_bytes > 0", name="ck_inquiry_attachments_size_positive"),
        sa.CheckConstraint(
            "scan_status IN ('pending', 'clean', 'infected', 'skipped')",
            name="ck_inquiry_attachments_scan_status",
        ),
        sa.ForeignKeyConstraint(["inquiry_id"], ["inquiries.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key", name="uq_inquiry_attachments_storage_key"),
    )
    op.create_index("ix_inquiry_attachments_inquiry_id", "inquiry_attachments", ["inquiry_id"])

    op.create_table(
        "inquiry_status_history",
        _id(),
        sa.Column("inquiry_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_status", sa.String(20), nullable=True),
        sa.Column("to_status", sa.String(20), nullable=False),
        sa.Column("changed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"from_status IS NULL OR from_status IN ({STATUSES})",
            name="ck_inquiry_status_history_from_status",
        ),
        sa.CheckConstraint(
            f"to_status IN ({STATUSES})", name="ck_inquiry_status_history_to_status"
        ),
        sa.ForeignKeyConstraint(["inquiry_id"], ["inquiries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["changed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_inquiry_status_history_inquiry_id", "inquiry_status_history", ["inquiry_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_inquiry_status_history_inquiry_id", table_name="inquiry_status_history")
    op.drop_table("inquiry_status_history")
    op.drop_index("ix_inquiry_attachments_inquiry_id", table_name="inquiry_attachments")
    op.drop_table("inquiry_attachments")
    op.drop_index("ix_inquiry_notes_inquiry_id", table_name="inquiry_notes")
    op.drop_table("inquiry_notes")
    op.drop_index("ix_inquiries_email_lower", table_name="inquiries")
    op.drop_index("ix_inquiries_assigned_to", table_name="inquiries")
    op.drop_index("ix_inquiries_status_created_at", table_name="inquiries")
    op.drop_table("inquiries")
