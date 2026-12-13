"""Workflow endpoints shared by every publishable resource (plan §4.4).

One factory builds submit / reject / publish / unpublish / archive / preview-token / delete for
a resource, so each resource differs only by its model, permission prefix and completeness
rule, and no resource can forget a permission check.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.models import User
from app.schemas import responses as out
from app.schemas.content import PublishRequest
from app.services.content_common import get_or_404
from app.services.preview import PREVIEW_TTL, create_preview_token
from app.services.workflow import apply_transition


def add_workflow_routes(
    router: APIRouter,
    *,
    model: Any,
    entity_type: str,
    permission: str,
    resource_key: str,
    label: str,
    item_model: Any,
    admin_get: Callable[[Session, UUID], dict[str, Any]],
    delete_fn: Callable[..., None],
    completeness: Callable[[Any], list[str]],
    before_publish: Callable[[Session, Any], None] | None = None,
    previewable: bool = True,
) -> None:
    def transition(action: str, required: str) -> None:
        def endpoint(
            item_id: UUID,
            request: Request,
            actor: User = Depends(require_permission(required)),  # noqa: B008
            session: Session = Depends(get_db),  # noqa: B008
        ) -> dict[str, Any]:
            item = get_or_404(session, model, item_id, label)
            apply_transition(
                session,
                item,
                action,
                actor=actor,
                request=request,
                entity_type=entity_type,
                completeness=completeness,
                before_publish=before_publish,
            )
            return {"data": admin_get(session, item_id)}

        endpoint.__name__ = f"{entity_type}_{action}"
        router.add_api_route(
            f"/{{item_id}}/{action}",
            endpoint,
            methods=["POST"],
            name=endpoint.__name__,
            response_model=out.one(item_model),
        )

    transition("submit", f"{permission}:submit")
    transition("reject", f"{permission}:publish")
    transition("unpublish", f"{permission}:publish")
    transition("archive", f"{permission}:publish")

    def publish(
        item_id: UUID,
        request: Request,
        body: Annotated[PublishRequest | None, Body()] = None,
        actor: User = Depends(require_permission(f"{permission}:publish")),  # noqa: B008
        session: Session = Depends(get_db),  # noqa: B008
    ) -> dict[str, Any]:
        item = get_or_404(session, model, item_id, label)
        apply_transition(
            session,
            item,
            "publish",
            actor=actor,
            request=request,
            entity_type=entity_type,
            completeness=completeness,
            published_at=body.published_at if body else None,
            before_publish=before_publish,
        )
        return {"data": admin_get(session, item_id)}

    publish.__name__ = f"{entity_type}_publish"
    router.add_api_route(
        "/{item_id}/publish",
        publish,
        methods=["POST"],
        name=publish.__name__,
        response_model=out.one(item_model),
    )

    def preview_token(
        item_id: UUID,
        _: User = Depends(require_permission(f"{permission}:read")),  # noqa: B008
        session: Session = Depends(get_db),  # noqa: B008
    ) -> dict[str, Any]:
        item = get_or_404(session, model, item_id, label)
        token = create_preview_token(resource_key, item.id)
        return {"data": {"token": token, "expires_in": int(PREVIEW_TTL.total_seconds())}}

    preview_token.__name__ = f"{entity_type}_preview_token"
    if previewable:
        router.add_api_route(
            "/{item_id}/preview-token",
            preview_token,
            methods=["POST"],
            name=preview_token.__name__,
            response_model=out.one(out.PreviewToken),
        )

    def remove(
        item_id: UUID,
        request: Request,
        actor: User = Depends(require_permission(f"{permission}:delete")),  # noqa: B008
        session: Session = Depends(get_db),  # noqa: B008
    ) -> Response:
        delete_fn(session, item_id, actor=actor, request=request)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    remove.__name__ = f"{entity_type}_delete"
    router.add_api_route(
        "/{item_id}", remove, methods=["DELETE"], status_code=204, name=remove.__name__
    )
