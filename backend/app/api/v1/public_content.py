"""Anonymous read-only content endpoints (plan §4.2).

Every query behind these routes goes through ``public_scope``; response models are the
``Public*`` schemas, which declare only fields that are safe to show.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.public_cache import preview_response, public_response
from app.core.constants import PROJECT_LIFECYCLE_STATUSES
from app.core.errors import NotFoundError
from app.schemas import content as schemas
from app.schemas.common import DataResponse, ListResponse
from app.services import (
    blog_service,
    case_study_service,
    product_service,
    project_service,
    service_service,
    taxonomy_service,
    update_service,
)
from app.services.preview import read_preview_token
from app.storage import StorageBackend, get_storage
from app.utils.pagination import Pagination, page_meta

router = APIRouter(prefix="/public", tags=["public"])

Db = Annotated[Session, Depends(get_db)]
Storage = Annotated[StorageBackend, Depends(get_storage)]


@router.get("/services", response_model=DataResponse[list[schemas.PublicServiceSummary]])
def public_services(request: Request, session: Db) -> Response:
    return public_response(
        request, list[schemas.PublicServiceSummary], service_service.list_public(session)
    )


@router.get("/services/{slug}", response_model=DataResponse[schemas.PublicService])
def public_service(slug: str, request: Request, session: Db, storage: Storage) -> Response:
    return public_response(
        request, schemas.PublicService, service_service.get_public(session, storage, slug)
    )


@router.get("/projects", response_model=ListResponse[schemas.PublicProjectSummary])
def public_projects(
    request: Request,
    pagination: Pagination,
    session: Db,
    storage: Storage,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category: Annotated[str | None, Query(max_length=140)] = None,
    status: Annotated[
        str | None, Query(pattern="^(" + "|".join(PROJECT_LIFECYCLE_STATUSES) + ")$")
    ] = None,
    technology: Annotated[str | None, Query(max_length=140)] = None,
    featured: bool | None = None,
    sort: Annotated[str | None, Query(pattern=project_service.SORT_PATTERN)] = None,
) -> Response:
    items, total = project_service.list_public(
        session,
        storage,
        q=q,
        category=category,
        status=status,
        technology=technology,
        featured=featured,
        sort=sort,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return public_response(
        request,
        schemas.PublicProjectSummary,
        items,
        meta=page_meta(pagination, total).model_dump(),
    )


@router.get("/projects/{slug}", response_model=DataResponse[schemas.PublicProject])
def public_project(slug: str, request: Request, session: Db, storage: Storage) -> Response:
    return public_response(
        request, schemas.PublicProject, project_service.get_public(session, storage, slug)
    )


@router.get("/project-categories", response_model=DataResponse[list[schemas.PublicCategoryCount]])
def public_project_categories(request: Request, session: Db) -> Response:
    return public_response(
        request,
        list[schemas.PublicCategoryCount],
        project_service.list_categories_public(session),
    )


@router.get("/case-studies", response_model=ListResponse[schemas.PublicCaseStudySummary])
def public_case_studies(
    request: Request, pagination: Pagination, session: Db, storage: Storage
) -> Response:
    items, total = case_study_service.list_public(
        session, storage, offset=pagination.offset, limit=pagination.limit
    )
    return public_response(
        request,
        schemas.PublicCaseStudySummary,
        items,
        meta=page_meta(pagination, total).model_dump(),
    )


@router.get("/case-studies/{slug}", response_model=DataResponse[schemas.PublicCaseStudy])
def public_case_study(slug: str, request: Request, session: Db, storage: Storage) -> Response:
    return public_response(
        request, schemas.PublicCaseStudy, case_study_service.get_public(session, storage, slug)
    )


@router.get("/technologies", response_model=DataResponse[list[schemas.PublicTechnologyGroup]])
def public_technologies(request: Request, session: Db) -> Response:
    return public_response(
        request,
        list[schemas.PublicTechnologyGroup],
        taxonomy_service.list_technologies_public(session),
    )


_PREVIEWS = {
    "products": (product_service.preview, schemas.PublicProduct),
    "updates": (update_service.preview, schemas.PublicUpdate),
    "blog-posts": (blog_service.preview, schemas.PublicBlogPost),
    "services": (service_service.preview, schemas.PublicService),
    "projects": (project_service.preview, schemas.PublicProject),
    "case-studies": (case_study_service.preview, schemas.PublicCaseStudy),
}


@router.get(
    "/preview/{token}",
    response_model=DataResponse[
        schemas.PublicProduct
        | schemas.PublicUpdate
        | schemas.PublicBlogPost
        | schemas.PublicService
        | schemas.PublicProject
        | schemas.PublicCaseStudy
    ],
)
def public_preview(token: str, session: Db, storage: Storage) -> Response:
    """Draft content in its public shape, for staff review. Never cached or indexed."""
    resource, item_id = read_preview_token(token)
    loader = _PREVIEWS.get(resource)
    if loader is None:
        raise NotFoundError("Not found.")
    build, model = loader
    return preview_response(model, build(session, storage, item_id))
