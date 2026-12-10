"""Blog posts: admin CRUD, tags, reading time, public reads and search."""

from __future__ import annotations

import math
import re
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, desc, exists, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import NotFoundError, PermissionDeniedError, UnprocessableError
from app.models import BlogCategory, BlogPost, PostTag, Tag, User
from app.repositories.public_scope import public_scope
from app.services.auth_service import permission_keys
from app.services.content_common import (
    MediaLookup,
    admin_columns,
    ensure_editable,
    like_pattern,
)
from app.services.crud import Crud
from app.storage import StorageBackend

RESOURCE = "blog_post"
WORDS_PER_MINUTE = 200
SORT_PATTERN = "^-?(published_at|title)$"
_TAGS = re.compile(r"<[^>]*>")


def reading_minutes(body: str | None) -> int | None:
    words = len(_TAGS.sub(" ", body or "").split())
    return max(1, math.ceil(words / WORDS_PER_MINUTE)) if words else None


def _validate(session: Session, item: BlogPost | None, data: dict[str, Any]) -> None:
    if data.get("category_id") and session.get(BlogCategory, data["category_id"]) is None:
        raise UnprocessableError("Category does not exist.", details={"field": "category_id"})
    if data.get("author_id"):
        author = session.get(User, data["author_id"])
        if author is None or not author.is_active:
            raise UnprocessableError("Author does not exist.", details={"field": "author_id"})


def _finalize(session: Session, item: BlogPost, data: dict[str, Any]) -> None:
    # Reading time follows the body unless the editor set it explicitly.
    if "body" in data and "reading_minutes" not in data:
        item.reading_minutes = reading_minutes(item.body)


def payload(item: BlogPost) -> dict[str, Any]:
    data = admin_columns(item)
    data["tags"] = [{"id": str(t.id), "name": t.name, "slug": t.slug} for t in item.tags]
    return data


crud = Crud(
    model=BlogPost,
    resource=RESOURCE,
    label="Blog post",
    name_attr="title",
    not_null={"title", "slug", "visibility", "author_id"},
    payload=payload,
    loaders=[selectinload(BlogPost.tags)],
    media_fields=("cover_media_id", "og_media_id"),
    validate=_validate,
    finalize=_finalize,
)


def completeness(item: BlogPost) -> list[str]:
    return [] if (item.excerpt or "").strip() and (item.body or "").strip() else ["excerpt", "body"]


def _check_author_rule(data: dict[str, Any], actor: User) -> None:
    if (
        data.get("author_id")
        and data["author_id"] != actor.id
        and f"{RESOURCE}:publish" not in set(permission_keys(actor))
    ):
        raise PermissionDeniedError(
            "Attributing a post to someone else requires publish permission."
        )


def create(session: Session, data: dict[str, Any], *, actor: User, request: Any) -> dict[str, Any]:
    _check_author_rule(data, actor)
    data.setdefault("author_id", actor.id)
    return crud.create(session, data, actor=actor, request=request)


def update(
    session: Session, post_id: UUID, data: dict[str, Any], *, actor: User, request: Any
) -> dict[str, Any]:
    _check_author_rule(data, actor)
    return crud.update(session, post_id, data, actor=actor, request=request)


def list_admin(
    session: Session,
    *,
    q: str | None,
    state: str | None,
    visibility: str | None,
    category_id: UUID | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    conditions: list[Any] = []
    if q:
        conditions.append(BlogPost.title.ilike(like_pattern(q), escape="\\"))
    if state:
        conditions.append(BlogPost.publication_state == state)
    if visibility:
        conditions.append(BlogPost.visibility == visibility)
    if category_id:
        conditions.append(BlogPost.category_id == category_id)
    return crud.list_admin(
        session, conditions, [BlogPost.updated_at.desc(), BlogPost.id], offset, limit
    )


def replace_tags(
    session: Session, post_id: UUID, tag_ids: list[UUID], *, actor: User
) -> dict[str, Any]:
    post = crud.load(session, post_id)
    ensure_editable(post, actor, RESOURCE)
    unique_ids = list(dict.fromkeys(tag_ids))
    found = {t.id: t for t in session.scalars(select(Tag).where(Tag.id.in_(unique_ids)))}
    if missing := [str(i) for i in unique_ids if i not in found]:
        raise UnprocessableError("Some tags do not exist.", details={"missing": missing})
    post.tags = [found[i] for i in unique_ids]
    post.updated_by = actor.id
    session.commit()
    return crud.get_admin(session, post_id)


# ---- public ----------------------------------------------------------------------------------


def _build(
    session: Session, storage: StorageBackend, posts: list[BlogPost], *, detail: bool
) -> list[dict[str, Any]]:
    authors = {
        u.id: u.full_name
        for u in session.scalars(select(User).where(User.id.in_({p.author_id for p in posts})))
    }
    ids = {p.cover_media_id for p in posts}
    if detail:
        ids |= {p.og_media_id for p in posts}
    media = MediaLookup(session, storage, ids)
    out: list[dict[str, Any]] = []
    for p in posts:
        row: dict[str, Any] = {
            "slug": p.slug,
            "title": p.title,
            "excerpt": p.excerpt,
            "published_at": p.published_at,
            "reading_minutes": p.reading_minutes,
            "cover": media.out(p.cover_media_id),
            "category": (
                {"id": str(p.category.id), "name": p.category.name, "slug": p.category.slug}
                if p.category
                else None
            ),
            "tags": [
                {"id": str(t.id), "name": t.name, "slug": t.slug}
                for t in sorted(p.tags, key=lambda t: t.name)
            ],
            "author_name": authors.get(p.author_id),  # name only, never the email
        }
        if detail:
            row["body"] = p.body
            row["seo"] = {
                "title": p.seo_title,
                "description": p.seo_description,
                "og_image": media.out(p.og_media_id),
            }
        out.append(row)
    return out


def _filters(
    session: Session, *, q: str | None, category: str | None, tag: str | None
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [public_scope(BlogPost)]
    if category:
        conditions.append(
            BlogPost.category_id.in_(select(BlogCategory.id).where(BlogCategory.slug == category))
        )
    if tag:
        conditions.append(
            exists().where(
                PostTag.post_id == BlogPost.id, PostTag.tag_id == Tag.id, Tag.slug == tag
            )
        )
    if q and q.strip():
        if session.get_bind().dialect.name == "postgresql":
            conditions.append(
                BlogPost.search.op("@@")(func.websearch_to_tsquery("english", q.strip()))
            )
        else:
            pattern = like_pattern(q)
            conditions.append(
                or_(
                    BlogPost.title.ilike(pattern, escape="\\"),
                    BlogPost.excerpt.ilike(pattern, escape="\\"),
                )
            )
    return conditions


_SORTS = {
    "published_at": (BlogPost.published_at, BlogPost.id),
    "-published_at": (desc(BlogPost.published_at), BlogPost.id),
    "title": (BlogPost.title, BlogPost.id),
    "-title": (desc(BlogPost.title), BlogPost.id),
}


def list_public(
    session: Session,
    storage: StorageBackend,
    *,
    q: str | None,
    category: str | None,
    tag: str | None,
    sort: str | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    conditions = _filters(session, q=q, category=category, tag=tag)
    total = int(session.scalar(select(func.count()).select_from(BlogPost).where(*conditions)) or 0)
    statement = (
        select(BlogPost)
        .where(*conditions)
        .options(joinedload(BlogPost.category), selectinload(BlogPost.tags))
    )
    if sort:
        statement = statement.order_by(*_SORTS[sort])
    elif q and q.strip() and session.get_bind().dialect.name == "postgresql":
        rank = func.ts_rank(BlogPost.search, func.websearch_to_tsquery("english", q.strip()))
        statement = statement.order_by(desc(rank), desc(BlogPost.published_at), BlogPost.id)
    else:
        statement = statement.order_by(*_SORTS["-published_at"])
    posts = list(session.scalars(statement.offset(offset).limit(limit)).all())
    return _build(session, storage, posts, detail=False), total


def get_public(session: Session, storage: StorageBackend, slug: str) -> dict[str, Any]:
    post = session.scalar(
        select(BlogPost)
        .where(BlogPost.slug == slug, public_scope(BlogPost))
        .options(joinedload(BlogPost.category), selectinload(BlogPost.tags))
    )
    if post is None:
        raise NotFoundError("Post not found.")
    return _build(session, storage, [post], detail=True)[0]


def preview(session: Session, storage: StorageBackend, post_id: UUID) -> dict[str, Any]:
    return _build(session, storage, [crud.load(session, post_id)], detail=True)[0]


def public_categories(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(
        select(BlogCategory, func.count(BlogPost.id))
        .join(BlogPost, BlogPost.category_id == BlogCategory.id)
        .where(public_scope(BlogPost))
        .group_by(BlogCategory.id)
        .order_by(BlogCategory.name)
    ).all()
    return [{"id": str(c.id), "name": c.name, "slug": c.slug, "post_count": n} for c, n in rows]


def public_tags(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(
        select(Tag, func.count(BlogPost.id))
        .join(PostTag, PostTag.tag_id == Tag.id)
        .join(BlogPost, BlogPost.id == PostTag.post_id)
        .where(public_scope(BlogPost))
        .group_by(Tag.id)
        .order_by(Tag.name)
    ).all()
    return [{"id": str(t.id), "name": t.name, "slug": t.slug, "post_count": n} for t, n in rows]
