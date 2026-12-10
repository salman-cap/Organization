"""Admin endpoints for services, projects, case studies, technologies and categories."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.api.v1.workflow_routes import add_workflow_routes
from app.core.constants import (
    PROJECT_LIFECYCLE_STATUSES,
    PUBLICATION_STATES,
    VISIBILITIES,
)
from app.models import CaseStudy, Project, Service, User
from app.schemas import content as schemas
from app.services import case_study_service, project_service, service_service, taxonomy_service
from app.utils.pagination import Pagination, paginated

State = Annotated[str | None, Query(pattern="^(" + "|".join(PUBLICATION_STATES) + ")$")]
Visibility = Annotated[str | None, Query(pattern="^(" + "|".join(VISIBILITIES) + ")$")]
Search = Annotated[str | None, Query(max_length=100)]
Db = Annotated[Session, Depends(get_db)]


def _perm(name: str) -> Any:
    return Depends(require_permission(name))


# ---- services --------------------------------------------------------------------------------

services = APIRouter(prefix="/admin/services", tags=["admin-services"])


@services.get("", dependencies=[_perm("service:read")])
def list_services(
    pagination: Pagination,
    session: Db,
    q: Search = None,
    state: State = None,
    visibility: Visibility = None,
) -> dict[str, Any]:
    items, total = service_service.list_admin(
        session,
        q=q,
        state=state,
        visibility=visibility,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return paginated(items, total, pagination)


@services.put("/reorder")
def reorder_services(
    payload: schemas.ReorderPut,
    session: Db,
    _: User = _perm("service:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": service_service.reorder(session, payload.items)}


@services.post("", status_code=status.HTTP_201_CREATED)
def create_service(
    payload: schemas.ServiceCreate,
    request: Request,
    session: Db,
    actor: User = _perm("service:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": service_service.create(session, payload, actor=actor, request=request)}


@services.get("/{item_id}", dependencies=[_perm("service:read")])
def get_service(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": service_service.get_admin(session, item_id)}


@services.patch("/{item_id}")
def update_service(
    item_id: UUID,
    payload: schemas.ServicePatch,
    request: Request,
    session: Db,
    actor: User = _perm("service:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": service_service.update(session, item_id, payload, actor=actor, request=request)}


@services.put("/{item_id}/points")
def put_service_points(
    item_id: UUID,
    payload: schemas.ServicePointsPut,
    session: Db,
    actor: User = _perm("service:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": service_service.replace_points(session, item_id, payload.items, actor=actor)}


@services.put("/{item_id}/technologies")
def put_service_technologies(
    item_id: UUID,
    payload: schemas.TechnologyIdsPut,
    session: Db,
    actor: User = _perm("service:write"),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": service_service.replace_technologies(
            session, item_id, payload.technology_ids, actor=actor
        )
    }


add_workflow_routes(
    services,
    model=Service,
    entity_type="service",
    permission="service",
    resource_key="services",
    label="Service",
    admin_get=service_service.get_admin,
    delete_fn=service_service.delete,
    completeness=service_service.completeness,
)

# ---- projects --------------------------------------------------------------------------------

projects = APIRouter(prefix="/admin/projects", tags=["admin-projects"])
LifecycleStatus = Annotated[
    str | None, Query(pattern="^(" + "|".join(PROJECT_LIFECYCLE_STATUSES) + ")$")
]


@projects.get("", dependencies=[_perm("project:read")])
def list_projects(
    pagination: Pagination,
    session: Db,
    q: Search = None,
    state: State = None,
    visibility: Visibility = None,
    category_id: UUID | None = None,
    lifecycle_status: LifecycleStatus = None,
) -> dict[str, Any]:
    items, total = project_service.list_admin(
        session,
        q=q,
        state=state,
        visibility=visibility,
        category_id=category_id,
        lifecycle_status=lifecycle_status,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return paginated(items, total, pagination)


@projects.post("", status_code=status.HTTP_201_CREATED)
def create_project(
    payload: schemas.ProjectCreate,
    request: Request,
    session: Db,
    actor: User = _perm("project:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": project_service.create(session, payload, actor=actor, request=request)}


@projects.get("/{item_id}", dependencies=[_perm("project:read")])
def get_project(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": project_service.get_admin(session, item_id)}


@projects.patch("/{item_id}")
def update_project(
    item_id: UUID,
    payload: schemas.ProjectPatch,
    request: Request,
    session: Db,
    actor: User = _perm("project:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": project_service.update(session, item_id, payload, actor=actor, request=request)}


@projects.put("/{item_id}/points")
def put_project_points(
    item_id: UUID,
    payload: schemas.ProjectPointsPut,
    session: Db,
    actor: User = _perm("project:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": project_service.replace_points(session, item_id, payload.items, actor=actor)}


@projects.put("/{item_id}/technologies")
def put_project_technologies(
    item_id: UUID,
    payload: schemas.TechnologyIdsPut,
    session: Db,
    actor: User = _perm("project:write"),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": project_service.replace_technologies(
            session, item_id, payload.technology_ids, actor=actor
        )
    }


@projects.put("/{item_id}/media")
def put_project_media(
    item_id: UUID,
    payload: schemas.ProjectMediaPut,
    session: Db,
    actor: User = _perm("project:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": project_service.replace_media(session, item_id, payload.items, actor=actor)}


add_workflow_routes(
    projects,
    model=Project,
    entity_type="project",
    permission="project",
    resource_key="projects",
    label="Project",
    admin_get=project_service.get_admin,
    delete_fn=project_service.delete,
    completeness=project_service.completeness,
)

# ---- case studies ----------------------------------------------------------------------------

case_studies = APIRouter(prefix="/admin/case-studies", tags=["admin-case-studies"])


@case_studies.get("", dependencies=[_perm("case_study:read")])
def list_case_studies(
    pagination: Pagination,
    session: Db,
    q: Search = None,
    state: State = None,
    visibility: Visibility = None,
) -> dict[str, Any]:
    items, total = case_study_service.list_admin(
        session,
        q=q,
        state=state,
        visibility=visibility,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return paginated(items, total, pagination)


@case_studies.post("", status_code=status.HTTP_201_CREATED)
def create_case_study(
    payload: schemas.CaseStudyCreate,
    request: Request,
    session: Db,
    actor: User = _perm("case_study:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": case_study_service.create(session, payload, actor=actor, request=request)}


@case_studies.get("/{item_id}", dependencies=[_perm("case_study:read")])
def get_case_study(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": case_study_service.get_admin(session, item_id)}


@case_studies.patch("/{item_id}")
def update_case_study(
    item_id: UUID,
    payload: schemas.CaseStudyPatch,
    request: Request,
    session: Db,
    actor: User = _perm("case_study:write"),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": case_study_service.update(session, item_id, payload, actor=actor, request=request)
    }


@case_studies.put("/{item_id}/results")
def put_case_study_results(
    item_id: UUID,
    payload: schemas.ResultsPut,
    session: Db,
    actor: User = _perm("case_study:write"),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": case_study_service.replace_results(session, item_id, payload.items, actor=actor)
    }


@case_studies.post("/{item_id}/results/{result_id}/verify")
def verify_case_study_result(
    item_id: UUID,
    result_id: UUID,
    payload: schemas.VerifyResultRequest,
    request: Request,
    session: Db,
    actor: User = _perm("case_study:verify"),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": case_study_service.verify_result(
            session,
            item_id,
            result_id,
            client_approved=payload.client_approved,
            actor=actor,
            request=request,
        )
    }


@case_studies.put("/{item_id}/media")
def put_case_study_media(
    item_id: UUID,
    payload: schemas.CaseStudyMediaPut,
    session: Db,
    actor: User = _perm("case_study:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": case_study_service.replace_media(session, item_id, payload.items, actor=actor)}


@case_studies.put("/{item_id}/related-projects")
def put_case_study_related(
    item_id: UUID,
    payload: schemas.RelatedProjectsPut,
    session: Db,
    actor: User = _perm("case_study:write"),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": case_study_service.replace_related_projects(
            session, item_id, payload.project_ids, actor=actor
        )
    }


add_workflow_routes(
    case_studies,
    model=CaseStudy,
    entity_type="case_study",
    permission="case_study",
    resource_key="case-studies",
    label="Case study",
    admin_get=case_study_service.get_admin,
    delete_fn=case_study_service.delete,
    completeness=case_study_service.completeness,
)

# ---- technologies and categories -------------------------------------------------------------

technologies = APIRouter(prefix="/admin/technologies", tags=["admin-technologies"])
categories = APIRouter(prefix="/admin/project-categories", tags=["admin-project-categories"])


@technologies.get("", dependencies=[_perm("technology:read")])
def list_technologies(pagination: Pagination, session: Db, q: Search = None) -> dict[str, Any]:
    items, total = taxonomy_service.list_technologies(
        session, q, pagination.offset, pagination.limit
    )
    return paginated(items, total, pagination)


@technologies.post("", status_code=status.HTTP_201_CREATED)
def create_technology(
    payload: schemas.TechnologyCreate,
    request: Request,
    session: Db,
    actor: User = _perm("technology:write"),  # noqa: B008
) -> dict[str, Any]:
    data = payload.model_dump(exclude_unset=True)
    return {"data": taxonomy_service.create_technology(session, data, actor, request)}


@technologies.get("/{item_id}", dependencies=[_perm("technology:read")])
def get_technology(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": taxonomy_service.get_technology(session, item_id)}


@technologies.patch("/{item_id}")
def update_technology(
    item_id: UUID,
    payload: schemas.TechnologyPatch,
    request: Request,
    session: Db,
    actor: User = _perm("technology:write"),  # noqa: B008
) -> dict[str, Any]:
    data = payload.model_dump(exclude_unset=True)
    return {"data": taxonomy_service.update_technology(session, item_id, data, actor, request)}


@technologies.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_technology(
    item_id: UUID,
    request: Request,
    session: Db,
    actor: User = _perm("technology:delete"),  # noqa: B008
) -> Response:
    taxonomy_service.delete_technology(session, item_id, actor, request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@categories.get("", dependencies=[_perm("taxonomy:read")])
def list_categories(pagination: Pagination, session: Db, q: Search = None) -> dict[str, Any]:
    items, total = taxonomy_service.list_categories(session, q, pagination.offset, pagination.limit)
    return paginated(items, total, pagination)


@categories.post("", status_code=status.HTTP_201_CREATED)
def create_category(
    payload: schemas.CategoryCreate,
    request: Request,
    session: Db,
    actor: User = _perm("taxonomy:write"),  # noqa: B008
) -> dict[str, Any]:
    data = payload.model_dump(exclude_unset=True)
    return {"data": taxonomy_service.create_category(session, data, actor, request)}


@categories.get("/{item_id}", dependencies=[_perm("taxonomy:read")])
def get_category(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": taxonomy_service.get_category(session, item_id)}


@categories.patch("/{item_id}")
def update_category(
    item_id: UUID,
    payload: schemas.CategoryPatch,
    request: Request,
    session: Db,
    actor: User = _perm("taxonomy:write"),  # noqa: B008
) -> dict[str, Any]:
    data = payload.model_dump(exclude_unset=True)
    return {"data": taxonomy_service.update_category(session, item_id, data, actor, request)}


@categories.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    item_id: UUID,
    request: Request,
    session: Db,
    actor: User = _perm("taxonomy:delete"),  # noqa: B008
) -> Response:
    taxonomy_service.delete_category(session, item_id, actor, request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


routers = [services, projects, case_studies, technologies, categories]
