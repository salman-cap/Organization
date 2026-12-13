"""Admin endpoints for products, updates, blog, testimonials, team and milestones."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.api.v1.workflow_routes import add_workflow_routes
from app.core.constants import (
    PRODUCT_STATUSES,
    PUBLICATION_STATES,
    UPDATE_CATEGORIES,
    VISIBILITIES,
)
from app.models import BlogPost, Product, Testimonial, Update
from app.models import User as UserModel
from app.schemas import content as schemas
from app.schemas import responses as out
from app.services import (
    blog_service,
    milestone_service,
    people_service,
    product_service,
    taxonomy_service,
    update_service,
)
from app.utils.pagination import Pagination, paginated

State = Annotated[str | None, Query(pattern="^(" + "|".join(PUBLICATION_STATES) + ")$")]
Visibility = Annotated[str | None, Query(pattern="^(" + "|".join(VISIBILITIES) + ")$")]
Search = Annotated[str | None, Query(max_length=100)]
Db = Annotated[Session, Depends(get_db)]


def _perm(name: str) -> Any:
    return Depends(require_permission(name))


def dump(payload: Any) -> dict[str, Any]:
    return payload.model_dump(exclude_unset=True)  # type: ignore[no-any-return]


# ---- products --------------------------------------------------------------------------------

products = APIRouter(prefix="/admin/products", tags=["admin-products"])


@products.get("", dependencies=[_perm("product:read")], response_model=out.page(out.ProductAdmin))
def list_products(
    pagination: Pagination,
    session: Db,
    q: Search = None,
    state: State = None,
    visibility: Visibility = None,
    status_: Annotated[
        str | None, Query(alias="status", pattern="^(" + "|".join(PRODUCT_STATUSES) + ")$")
    ] = None,
) -> dict[str, Any]:
    items, total = product_service.list_admin(
        session,
        q=q,
        state=state,
        visibility=visibility,
        status=status_,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return paginated(items, total, pagination)


@products.post("", status_code=status.HTTP_201_CREATED, response_model=out.one(out.ProductAdmin))
def create_product(
    payload: schemas.ProductCreate,
    request: Request,
    session: Db,
    actor: UserModel = _perm("product:write"),  # noqa: B008
) -> dict[str, Any]:
    data = product_service.crud.create(session, dump(payload), actor=actor, request=request)
    return {"data": data}


@products.get(
    "/{item_id}", dependencies=[_perm("product:read")], response_model=out.one(out.ProductAdmin)
)
def get_product(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": product_service.crud.get_admin(session, item_id)}


@products.patch("/{item_id}", response_model=out.one(out.ProductAdmin))
def update_product(
    item_id: UUID,
    payload: schemas.ProductPatch,
    request: Request,
    session: Db,
    actor: UserModel = _perm("product:write"),  # noqa: B008
) -> dict[str, Any]:
    data = product_service.crud.update(
        session, item_id, dump(payload), actor=actor, request=request
    )
    return {"data": data}


@products.put("/{item_id}/features", response_model=out.one(out.ProductAdmin))
def put_product_features(
    item_id: UUID,
    payload: schemas.ProductFeaturesPut,
    session: Db,
    actor: UserModel = _perm("product:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": product_service.replace_features(session, item_id, payload.items, actor=actor)}


@products.put("/{item_id}/media", response_model=out.one(out.ProductAdmin))
def put_product_media(
    item_id: UUID,
    payload: schemas.ProductMediaPut,
    session: Db,
    actor: UserModel = _perm("product:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": product_service.replace_media(session, item_id, payload.items, actor=actor)}


@products.put("/{item_id}/technologies", response_model=out.one(out.ProductAdmin))
def put_product_technologies(
    item_id: UUID,
    payload: schemas.TechnologyIdsPut,
    session: Db,
    actor: UserModel = _perm("product:write"),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": product_service.replace_technologies(
            session, item_id, payload.technology_ids, actor=actor
        )
    }


@products.get(
    "/{item_id}/milestones",
    dependencies=[_perm("product:read")],
    response_model=out.many(out.MilestoneOut),
)
def get_product_milestones(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": milestone_service.list_milestones(session, "product", item_id)}


@products.put("/{item_id}/milestones", response_model=out.many(out.MilestoneOut))
def put_product_milestones(
    item_id: UUID,
    payload: schemas.MilestonesPut,
    session: Db,
    actor: UserModel = _perm("product:write"),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": milestone_service.replace_milestones(
            session, "product", item_id, payload.items, actor=actor
        )
    }


def _crud_delete(crud: Any) -> Any:
    def delete(session: Session, item_id: UUID, *, actor: UserModel, request: Request) -> None:
        crud.delete(session, item_id, actor=actor, request=request)

    return delete


add_workflow_routes(
    products,
    model=Product,
    entity_type="product",
    item_model=out.ProductAdmin,
    permission="product",
    resource_key="products",
    label="Product",
    admin_get=product_service.crud.get_admin,
    delete_fn=_crud_delete(product_service.crud),
    completeness=product_service.completeness,
)

# Milestones for projects live next to the project routes but are served from here.
project_milestones = APIRouter(prefix="/admin/projects", tags=["admin-projects"])


@project_milestones.get(
    "/{item_id}/milestones",
    dependencies=[_perm("project:read")],
    response_model=out.many(out.MilestoneOut),
)
def get_project_milestones(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": milestone_service.list_milestones(session, "project", item_id)}


@project_milestones.put("/{item_id}/milestones", response_model=out.many(out.MilestoneOut))
def put_project_milestones(
    item_id: UUID,
    payload: schemas.MilestonesPut,
    session: Db,
    actor: UserModel = _perm("project:write"),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": milestone_service.replace_milestones(
            session, "project", item_id, payload.items, actor=actor
        )
    }


# ---- updates ---------------------------------------------------------------------------------

updates = APIRouter(prefix="/admin/updates", tags=["admin-updates"])


@updates.get("", dependencies=[_perm("update:read")], response_model=out.page(out.UpdateAdmin))
def list_updates(
    pagination: Pagination,
    session: Db,
    q: Search = None,
    state: State = None,
    visibility: Visibility = None,
    category: Annotated[
        str | None, Query(pattern="^(" + "|".join(UPDATE_CATEGORIES) + ")$")
    ] = None,
) -> dict[str, Any]:
    items, total = update_service.list_admin(
        session,
        q=q,
        state=state,
        visibility=visibility,
        category=category,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return paginated(items, total, pagination)


@updates.post("", status_code=status.HTTP_201_CREATED, response_model=out.one(out.UpdateAdmin))
def create_update(
    payload: schemas.UpdateCreate,
    request: Request,
    session: Db,
    actor: UserModel = _perm("update:write"),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": update_service.crud.create(session, dump(payload), actor=actor, request=request)
    }


@updates.get(
    "/{item_id}", dependencies=[_perm("update:read")], response_model=out.one(out.UpdateAdmin)
)
def get_update(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": update_service.crud.get_admin(session, item_id)}


@updates.patch("/{item_id}", response_model=out.one(out.UpdateAdmin))
def patch_update(
    item_id: UUID,
    payload: schemas.UpdatePatch,
    request: Request,
    session: Db,
    actor: UserModel = _perm("update:write"),  # noqa: B008
) -> dict[str, Any]:
    data = update_service.crud.update(session, item_id, dump(payload), actor=actor, request=request)
    return {"data": data}


add_workflow_routes(
    updates,
    model=Update,
    entity_type="update",
    item_model=out.UpdateAdmin,
    permission="update",
    resource_key="updates",
    label="Update",
    admin_get=update_service.crud.get_admin,
    delete_fn=_crud_delete(update_service.crud),
    completeness=update_service.completeness,
    before_publish=update_service.guard_publish,
)

# ---- blog ------------------------------------------------------------------------------------

posts = APIRouter(prefix="/admin/blog/posts", tags=["admin-blog"])


@posts.get("", dependencies=[_perm("blog_post:read")], response_model=out.page(out.BlogPostAdmin))
def list_posts(
    pagination: Pagination,
    session: Db,
    q: Search = None,
    state: State = None,
    visibility: Visibility = None,
    category_id: UUID | None = None,
) -> dict[str, Any]:
    items, total = blog_service.list_admin(
        session,
        q=q,
        state=state,
        visibility=visibility,
        category_id=category_id,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return paginated(items, total, pagination)


@posts.post("", status_code=status.HTTP_201_CREATED, response_model=out.one(out.BlogPostAdmin))
def create_post(
    payload: schemas.BlogPostCreate,
    request: Request,
    session: Db,
    actor: UserModel = _perm("blog_post:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": blog_service.create(session, dump(payload), actor=actor, request=request)}


@posts.get(
    "/{item_id}", dependencies=[_perm("blog_post:read")], response_model=out.one(out.BlogPostAdmin)
)
def get_post(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": blog_service.crud.get_admin(session, item_id)}


@posts.patch("/{item_id}", response_model=out.one(out.BlogPostAdmin))
def patch_post(
    item_id: UUID,
    payload: schemas.BlogPostPatch,
    request: Request,
    session: Db,
    actor: UserModel = _perm("blog_post:write"),  # noqa: B008
) -> dict[str, Any]:
    data = blog_service.update(session, item_id, dump(payload), actor=actor, request=request)
    return {"data": data}


@posts.put("/{item_id}/tags", response_model=out.one(out.BlogPostAdmin))
def put_post_tags(
    item_id: UUID,
    payload: schemas.TagIdsPut,
    session: Db,
    actor: UserModel = _perm("blog_post:write"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": blog_service.replace_tags(session, item_id, payload.tag_ids, actor=actor)}


add_workflow_routes(
    posts,
    model=BlogPost,
    entity_type="blog_post",
    item_model=out.BlogPostAdmin,
    permission="blog_post",
    resource_key="blog-posts",
    label="Blog post",
    admin_get=blog_service.crud.get_admin,
    delete_fn=_crud_delete(blog_service.crud),
    completeness=blog_service.completeness,
)


def _named_routes(prefix: str, kind: str, tag: str, model: Any) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])

    @router.get(
        "",
        dependencies=[_perm("taxonomy:read")],
        name=f"list_{kind}",
        response_model=out.page(model),
    )
    def list_items(pagination: Pagination, session: Db, q: Search = None) -> dict[str, Any]:
        items, total = taxonomy_service.list_named(
            session, kind, q, pagination.offset, pagination.limit
        )
        return paginated(items, total, pagination)

    @router.post(
        "",
        status_code=status.HTTP_201_CREATED,
        name=f"create_{kind}",
        response_model=out.one(model),
    )
    def create_item(
        payload: schemas.NamedCreate,
        request: Request,
        session: Db,
        actor: UserModel = _perm("taxonomy:write"),  # noqa: B008
    ) -> dict[str, Any]:
        return {"data": taxonomy_service.create_named(session, kind, dump(payload), actor, request)}

    @router.get(
        "/{item_id}",
        dependencies=[_perm("taxonomy:read")],
        name=f"get_{kind}",
        response_model=out.one(model),
    )
    def get_item(item_id: UUID, session: Db) -> dict[str, Any]:
        return {"data": taxonomy_service.get_named(session, kind, item_id)}

    @router.patch("/{item_id}", name=f"update_{kind}", response_model=out.one(model))
    def update_item(
        item_id: UUID,
        payload: schemas.NamedPatch,
        request: Request,
        session: Db,
        actor: UserModel = _perm("taxonomy:write"),  # noqa: B008
    ) -> dict[str, Any]:
        data = taxonomy_service.update_named(session, kind, item_id, dump(payload), actor, request)
        return {"data": data}

    @router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT, name=f"delete_{kind}")
    def delete_item(
        item_id: UUID,
        request: Request,
        session: Db,
        actor: UserModel = _perm("taxonomy:delete"),  # noqa: B008
    ) -> Response:
        taxonomy_service.delete_named(session, kind, item_id, actor, request)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router


blog_categories = _named_routes(
    "/admin/blog/categories", "category", "admin-blog-categories", out.BlogCategoryAdmin
)
tags = _named_routes("/admin/tags", "tag", "admin-tags", out.TagAdmin)

# ---- testimonials ----------------------------------------------------------------------------

testimonials = APIRouter(prefix="/admin/testimonials", tags=["admin-testimonials"])


@testimonials.get(
    "", dependencies=[_perm("testimonial:read")], response_model=out.page(out.TestimonialAdmin)
)
def list_testimonials(
    pagination: Pagination,
    session: Db,
    q: Search = None,
    state: State = None,
    approved: bool | None = None,
) -> dict[str, Any]:
    items, total = people_service.list_testimonials(
        session,
        q=q,
        state=state,
        approved=approved,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return paginated(items, total, pagination)


@testimonials.post(
    "", status_code=status.HTTP_201_CREATED, response_model=out.one(out.TestimonialAdmin)
)
def create_testimonial(
    payload: schemas.TestimonialCreate,
    request: Request,
    session: Db,
    actor: UserModel = _perm("testimonial:write"),  # noqa: B008
) -> dict[str, Any]:
    data = people_service.testimonials.create(session, dump(payload), actor=actor, request=request)
    return {"data": data}


@testimonials.get(
    "/{item_id}",
    dependencies=[_perm("testimonial:read")],
    response_model=out.one(out.TestimonialAdmin),
)
def get_testimonial(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": people_service.testimonials.get_admin(session, item_id)}


@testimonials.patch("/{item_id}", response_model=out.one(out.TestimonialAdmin))
def patch_testimonial(
    item_id: UUID,
    payload: schemas.TestimonialPatch,
    request: Request,
    session: Db,
    actor: UserModel = _perm("testimonial:write"),  # noqa: B008
) -> dict[str, Any]:
    data = people_service.testimonials.update(
        session, item_id, dump(payload), actor=actor, request=request
    )
    return {"data": data}


@testimonials.post("/{item_id}/approve", response_model=out.one(out.TestimonialAdmin))
def approve_testimonial(
    item_id: UUID,
    payload: schemas.ApproveRequest,
    request: Request,
    session: Db,
    actor: UserModel = _perm("testimonial:approve"),  # noqa: B008
) -> dict[str, Any]:
    data = people_service.approve(
        session, item_id, payload.consent_note, actor=actor, request=request
    )
    return {"data": data}


@testimonials.post("/{item_id}/unapprove", response_model=out.one(out.TestimonialAdmin))
def unapprove_testimonial(
    item_id: UUID,
    request: Request,
    session: Db,
    actor: UserModel = _perm("testimonial:approve"),  # noqa: B008
) -> dict[str, Any]:
    return {"data": people_service.unapprove(session, item_id, actor=actor, request=request)}


add_workflow_routes(
    testimonials,
    model=Testimonial,
    entity_type="testimonial",
    item_model=out.TestimonialAdmin,
    permission="testimonial",
    resource_key="testimonials",
    label="Testimonial",
    admin_get=people_service.testimonials.get_admin,
    delete_fn=_crud_delete(people_service.testimonials),
    completeness=lambda _item: [],
    before_publish=people_service.require_approved,
    previewable=False,
)

# ---- team ------------------------------------------------------------------------------------

team = APIRouter(prefix="/admin/team", tags=["admin-team"])


@team.get("", dependencies=[_perm("team:read")], response_model=out.page(out.TeamMemberAdmin))
def list_team(pagination: Pagination, session: Db, q: Search = None) -> dict[str, Any]:
    items, total = people_service.list_team(
        session, q=q, offset=pagination.offset, limit=pagination.limit
    )
    return paginated(items, total, pagination)


@team.post("", status_code=status.HTTP_201_CREATED, response_model=out.one(out.TeamMemberAdmin))
def create_member(
    payload: schemas.TeamCreate,
    request: Request,
    session: Db,
    actor: UserModel = _perm("team:write"),  # noqa: B008
) -> dict[str, Any]:
    return {
        "data": people_service.team.create(session, dump(payload), actor=actor, request=request)
    }


@team.get(
    "/{item_id}", dependencies=[_perm("team:read")], response_model=out.one(out.TeamMemberAdmin)
)
def get_member(item_id: UUID, session: Db) -> dict[str, Any]:
    return {"data": people_service.team.get_admin(session, item_id)}


@team.patch("/{item_id}", response_model=out.one(out.TeamMemberAdmin))
def patch_member(
    item_id: UUID,
    payload: schemas.TeamPatch,
    request: Request,
    session: Db,
    actor: UserModel = _perm("team:write"),  # noqa: B008
) -> dict[str, Any]:
    data = people_service.team.update(session, item_id, dump(payload), actor=actor, request=request)
    return {"data": data}


@team.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_member(
    item_id: UUID,
    request: Request,
    session: Db,
    actor: UserModel = _perm("team:delete"),  # noqa: B008
) -> Response:
    people_service.team.delete(session, item_id, actor=actor, request=request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


routers = [
    products,
    project_milestones,
    updates,
    posts,
    blog_categories,
    tags,
    testimonials,
    team,
]
