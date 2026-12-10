"""Minimal valid rows for schema tests.

Each helper creates and flushes one row with the fewest fields the schema requires, so a
test can state only the field it is probing.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import (
    BlogCategory,
    BlogPost,
    CaseStudy,
    Inquiry,
    MediaAsset,
    Product,
    Project,
    ProjectCategory,
    Service,
    Technology,
    Update,
    User,
)

_counter = itertools.count(1)


def unique(prefix: str) -> str:
    return f"{prefix}-{next(_counter)}"


@contextmanager
def rejected(session: Session, by: str | None = None) -> Iterator[None]:
    """Assert the database refuses the statements in the block.

    Runs them in a savepoint so the surrounding test transaction stays usable afterwards.
    Used with Core statements (``session.execute(delete(...))``) and ``session.add`` so the
    *database* constraint is what is tested, not ORM-side cascade logic.

    ``by`` is a substring of the database error (normally the constraint name). Passing it
    proves the statement failed for the intended reason, not an unrelated one such as a
    missing required column.
    """
    with pytest.raises(DBAPIError) as caught:
        with session.begin_nested():
            yield
            session.flush()
    if by is not None:
        assert by in str(caught.value.orig), f"expected {by!r} in: {caught.value.orig}"


def add(session: Session, obj: Any) -> Any:
    session.add(obj)
    session.flush()
    return obj


def make_user(session: Session, **kw: Any) -> User:
    kw.setdefault("email", f"{unique('user')}@example.com")
    kw.setdefault("password_hash", "x")
    kw.setdefault("full_name", "Test User")
    return add(session, User(**kw))  # type: ignore[no-any-return]


def make_media(session: Session, **kw: Any) -> MediaAsset:
    kw.setdefault("storage_key", unique("media"))
    kw.setdefault("original_filename", "a.png")
    kw.setdefault("mime_type", "image/png")
    kw.setdefault("size_bytes", 10)
    return add(session, MediaAsset(**kw))  # type: ignore[no-any-return]


def make_category(session: Session, **kw: Any) -> ProjectCategory:
    name = unique("Category")
    kw.setdefault("name", name)
    kw.setdefault("slug", name.lower())
    return add(session, ProjectCategory(**kw))  # type: ignore[no-any-return]


def make_technology(session: Session, **kw: Any) -> Technology:
    name = unique("Tech")
    kw.setdefault("name", name)
    kw.setdefault("slug", name.lower())
    kw.setdefault("technology_group", "backend")
    return add(session, Technology(**kw))  # type: ignore[no-any-return]


def make_project(session: Session, **kw: Any) -> Project:
    slug = unique("project")
    kw.setdefault("name", slug)
    kw.setdefault("slug", slug)
    if "category_id" not in kw:
        kw["category_id"] = make_category(session).id
    return add(session, Project(**kw))  # type: ignore[no-any-return]


def make_service(session: Session, **kw: Any) -> Service:
    slug = unique("service")
    kw.setdefault("name", slug)
    kw.setdefault("slug", slug)
    return add(session, Service(**kw))  # type: ignore[no-any-return]


def make_product(session: Session, **kw: Any) -> Product:
    slug = unique("product")
    kw.setdefault("name", slug)
    kw.setdefault("slug", slug)
    return add(session, Product(**kw))  # type: ignore[no-any-return]


def make_update(session: Session, **kw: Any) -> Update:
    slug = unique("update")
    kw.setdefault("title", slug)
    kw.setdefault("slug", slug)
    kw.setdefault("category", "company_news")
    return add(session, Update(**kw))  # type: ignore[no-any-return]


def make_case_study(session: Session, **kw: Any) -> CaseStudy:
    slug = unique("case-study")
    kw.setdefault("title", slug)
    kw.setdefault("slug", slug)
    return add(session, CaseStudy(**kw))  # type: ignore[no-any-return]


def make_blog_category(session: Session, **kw: Any) -> BlogCategory:
    name = unique("Topic")
    kw.setdefault("name", name)
    kw.setdefault("slug", name.lower())
    return add(session, BlogCategory(**kw))  # type: ignore[no-any-return]


def make_post(session: Session, **kw: Any) -> BlogPost:
    slug = unique("post")
    kw.setdefault("title", slug)
    kw.setdefault("slug", slug)
    if "author_id" not in kw:
        kw["author_id"] = make_user(session).id
    return add(session, BlogPost(**kw))  # type: ignore[no-any-return]


def make_inquiry(session: Session, **kw: Any) -> Inquiry:
    kw.setdefault("reference_code", unique("SX"))
    kw.setdefault("full_name", "Ada Client")
    kw.setdefault("email", "Ada@Example.com")
    kw.setdefault("project_type", "web_application")
    kw.setdefault("description", "We need a web application to manage field service jobs.")
    kw.setdefault("consent_at", datetime.now(UTC))
    return add(session, Inquiry(**kw))  # type: ignore[no-any-return]
