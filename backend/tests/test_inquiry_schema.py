"""Database-level guarantees for the inquiry tables (PostgreSQL only)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, inspect, select
from sqlalchemy.orm import Session

from app.models import (
    Inquiry,
    InquiryAttachment,
    InquiryNote,
    InquiryStatusHistory,
    User,
)
from tests.factories import add, make_inquiry, make_user, rejected, unique

pytestmark = pytest.mark.usefixtures("pg")


def make_attachment(pg: Session, inquiry: Inquiry, **kw: object) -> InquiryAttachment:
    kw.setdefault("storage_key", unique("private/att"))
    kw.setdefault("original_name", "brief.pdf")
    kw.setdefault("mime_type", "application/pdf")
    kw.setdefault("size_bytes", 1024)
    return add(pg, InquiryAttachment(inquiry_id=inquiry.id, **kw))  # type: ignore[no-any-return]


def test_defaults(pg: Session) -> None:
    inquiry = make_inquiry(pg)
    pg.refresh(inquiry)
    assert inquiry.status == "new"
    assert inquiry.preferred_contact == "email"
    assert inquiry.assigned_to is None
    assert inquiry.created_at is not None


def test_description_minimum_length(pg: Session) -> None:
    with rejected(pg, by="ck_inquiries_description_min_length"):
        make_inquiry(pg, description="too short")
    make_inquiry(pg, description="x" * 30)  # boundary is accepted


@pytest.mark.parametrize(
    ("column", "constraint"),
    [
        ("project_type", "ck_inquiries_project_type"),
        ("preferred_contact", "ck_inquiries_preferred_contact"),
        ("status", "ck_inquiries_status"),
    ],
)
def test_enum_columns_reject_unknown_values(pg: Session, column: str, constraint: str) -> None:
    with rejected(pg, by=constraint):
        make_inquiry(pg, **{column: "nonsense"})


def test_reference_code_is_unique(pg: Session) -> None:
    make_inquiry(pg, reference_code="SX-1")
    with rejected(pg, by="uq_inquiries_reference_code"):
        make_inquiry(pg, reference_code="SX-1")


def test_consent_is_required(pg: Session) -> None:
    with rejected(pg, by="consent_at"):
        add(
            pg,
            Inquiry(
                reference_code=unique("SX"),
                full_name="No Consent",
                email="n@example.com",
                project_type="web_application",
                description="A long enough description of the work to be done.",
            ),
        )


def test_email_lookup_index_is_case_insensitive(pg: Session) -> None:
    indexes = {ix["name"] for ix in inspect(pg.connection()).get_indexes("inquiries")}
    assert "ix_inquiries_email_lower" in indexes
    assert "ix_inquiries_status_created_at" in indexes


def test_children_cascade_with_inquiry(pg: Session) -> None:
    author = make_user(pg)
    inquiry = make_inquiry(pg)
    add(pg, InquiryNote(inquiry_id=inquiry.id, author_id=author.id, body="Called back"))
    make_attachment(pg, inquiry)
    add(pg, InquiryStatusHistory(inquiry_id=inquiry.id, from_status=None, to_status="new"))

    pg.execute(delete(Inquiry).where(Inquiry.id == inquiry.id))

    for model in (InquiryNote, InquiryAttachment, InquiryStatusHistory):
        assert pg.scalars(select(model).where(model.inquiry_id == inquiry.id)).all() == []


def test_note_author_cannot_be_deleted(pg: Session) -> None:
    author = make_user(pg)
    inquiry = make_inquiry(pg)
    add(pg, InquiryNote(inquiry_id=inquiry.id, author_id=author.id, body="Private"))
    with rejected(pg, by='on table "users"'):
        pg.execute(delete(User).where(User.id == author.id))


def test_assignee_deletion_unassigns(pg: Session) -> None:
    staff = make_user(pg)
    inquiry = make_inquiry(pg, assigned_to=staff.id)
    pg.execute(delete(User).where(User.id == staff.id))
    pg.expire(inquiry)
    assert inquiry.assigned_to is None


def test_attachment_rules(pg: Session) -> None:
    inquiry = make_inquiry(pg)
    attachment = make_attachment(pg, inquiry)
    pg.refresh(attachment)
    assert attachment.scan_status == "pending"

    with rejected(pg, by="ck_inquiry_attachments_size_positive"):
        make_attachment(pg, inquiry, size_bytes=0)
    with rejected(pg, by="ck_inquiry_attachments_scan_status"):
        make_attachment(pg, inquiry, scan_status="trusted")
    with rejected(pg, by="uq_inquiry_attachments_storage_key"):
        make_attachment(pg, inquiry, storage_key=attachment.storage_key)


def test_status_history_rules(pg: Session) -> None:
    inquiry = make_inquiry(pg)
    first = add(pg, InquiryStatusHistory(inquiry_id=inquiry.id, to_status="new"))
    assert first.from_status is None  # first entry has no previous state

    pg.refresh(first)
    assert first.changed_at <= datetime.now(UTC)

    with rejected(pg, by="ck_inquiry_status_history_to_status"):
        add(pg, InquiryStatusHistory(inquiry_id=inquiry.id, to_status="bogus"))
    with rejected(pg, by="ck_inquiry_status_history_from_status"):
        add(pg, InquiryStatusHistory(inquiry_id=inquiry.id, from_status="bogus", to_status="new"))
