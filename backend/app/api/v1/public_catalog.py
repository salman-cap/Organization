"""Anonymous read-only endpoints for products, updates, blog, testimonials and discovery."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.public_cache import CACHE_CONTROL, public_response
from app.core.constants import PRODUCT_STATUSES, UPDATE_CATEGORIES
from app.schemas import content as schemas
from app.schemas.common import DataResponse, ListResponse
from app.services import (
    blog_service,
    discovery_service,
    people_service,
    product_service,
    update_service,
)
from app.storage import StorageBackend, get_storage
from app.utils.pagination import Pagination, page_meta

router = APIRouter(prefix="/public", tags=["public"])

Db = Annotated[Session, Depends(get_db)]
Storage = Annotated[StorageBackend, Depends(get_storage)]


def _meta(pagination: Pagination, total: int) -> dict[str, int]:
    return page_meta(pagination, total).model_dump()


@router.get("/products", response_model=ListResponse[schemas.PublicProductSummary])
def public_products(
    request: Request,
    pagination: Pagination,
    session: Db,
    storage: Storage,
    status: Annotated[str | None, Query(pattern="^(" + "|".join(PRODUCT_STATUSES) + ")$")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Response:
    items, total = product_service.list_public(
        session, storage, status=status, q=q, offset=pagination.offset, limit=pagination.limit
    )
    return public_response(
        request, schemas.PublicProductSummary, items, meta=_meta(pagination, total)
    )


@router.get("/products/{slug}", response_model=DataResponse[schemas.PublicProduct])
def public_product(slug: str, request: Request, session: Db, storage: Storage) -> Response:
    return public_response(
        request, schemas.PublicProduct, product_service.get_public(session, storage, slug)
    )


@router.get("/ongoing", response_model=DataResponse[schemas.PublicOngoing])
def public_ongoing(request: Request, session: Db, storage: Storage) -> Response:
    return public_response(
        request, schemas.PublicOngoing, discovery_service.ongoing(session, storage)
    )


@router.get("/updates", response_model=ListResponse[schemas.PublicUpdateSummary])
def public_updates(
    request: Request,
    pagination: Pagination,
    session: Db,
    storage: Storage,
    category: Annotated[
        str | None, Query(pattern="^(" + "|".join(UPDATE_CATEGORIES) + ")$")
    ] = None,
) -> Response:
    items, total = update_service.list_public(
        session, storage, category=category, offset=pagination.offset, limit=pagination.limit
    )
    return public_response(
        request, schemas.PublicUpdateSummary, items, meta=_meta(pagination, total)
    )


@router.get("/updates/{slug}", response_model=DataResponse[schemas.PublicUpdate])
def public_update(slug: str, request: Request, session: Db, storage: Storage) -> Response:
    return public_response(
        request, schemas.PublicUpdate, update_service.get_public(session, storage, slug)
    )


@router.get("/blog/posts", response_model=ListResponse[schemas.PublicBlogPostSummary])
def public_posts(
    request: Request,
    pagination: Pagination,
    session: Db,
    storage: Storage,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category: Annotated[str | None, Query(max_length=140)] = None,
    tag: Annotated[str | None, Query(max_length=100)] = None,
    sort: Annotated[str | None, Query(pattern=blog_service.SORT_PATTERN)] = None,
) -> Response:
    items, total = blog_service.list_public(
        session,
        storage,
        q=q,
        category=category,
        tag=tag,
        sort=sort,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return public_response(
        request, schemas.PublicBlogPostSummary, items, meta=_meta(pagination, total)
    )


@router.get("/blog/posts/{slug}", response_model=DataResponse[schemas.PublicBlogPost])
def public_post(slug: str, request: Request, session: Db, storage: Storage) -> Response:
    return public_response(
        request, schemas.PublicBlogPost, blog_service.get_public(session, storage, slug)
    )


@router.get("/blog/categories", response_model=DataResponse[list[schemas.PublicTaxonomyCount]])
def public_blog_categories(request: Request, session: Db) -> Response:
    return public_response(
        request, list[schemas.PublicTaxonomyCount], blog_service.public_categories(session)
    )


@router.get("/blog/tags", response_model=DataResponse[list[schemas.PublicTaxonomyCount]])
def public_blog_tags(request: Request, session: Db) -> Response:
    return public_response(
        request, list[schemas.PublicTaxonomyCount], blog_service.public_tags(session)
    )


@router.get("/blog/feed.xml", response_class=Response)
def blog_feed(session: Db) -> Response:
    return Response(
        discovery_service.blog_feed_xml(session),
        media_type="application/rss+xml",
        headers={"Cache-Control": CACHE_CONTROL},
    )


@router.get("/testimonials", response_model=DataResponse[list[schemas.PublicTestimonial]])
def public_testimonials(request: Request, session: Db, storage: Storage) -> Response:
    return public_response(
        request,
        list[schemas.PublicTestimonial],
        people_service.list_public_testimonials(session, storage),
    )


@router.get("/team", response_model=DataResponse[list[schemas.PublicTeamMember]])
def public_team(request: Request, session: Db, storage: Storage) -> Response:
    return public_response(
        request, list[schemas.PublicTeamMember], people_service.list_public_team(session, storage)
    )


@router.get("/seo/urls", response_model=DataResponse[list[schemas.SeoUrl]])
def public_seo_urls(request: Request, session: Db) -> Response:
    return public_response(request, list[schemas.SeoUrl], discovery_service.seo_urls(session))
