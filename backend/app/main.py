from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute

from app.api.deps import current_user
from app.api.health import router as health_router
from app.api.v1.admin import router as admin_router
from app.api.v1.auth import router as auth_router
from app.api.v1.public import router as public_router
from app.core.config import Settings, settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.middleware.csrf import CsrfOriginMiddleware
from app.middleware.request_context import REQUEST_ID_HEADER, RequestContextMiddleware


def _route_requires_authentication(dependant: Any) -> bool:
    dependencies = getattr(dependant, "dependencies", [])
    for dependency in dependencies:
        if dependency.call is current_user or _route_requires_authentication(dependency):
            return True
    return False


def _route_requires_permission(dependant: Any) -> bool:
    dependencies = getattr(dependant, "dependencies", [])
    for dependency in dependencies:
        if getattr(dependency.call, "__required_permission__", None):
            return True
        if _route_requires_permission(dependency):
            return True
    return False


def verify_admin_routes_are_protected(application: FastAPI, api_prefix: str) -> None:
    """Fail fast if any admin route lacks authentication or a permission dependency."""
    admin_prefix = f"{api_prefix}/admin"
    for route in application.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith(admin_prefix):
            continue
        dependant = route.dependant
        if not _route_requires_authentication(dependant):
            raise RuntimeError(f"Admin route {route.path} is missing authentication.")
        if not _route_requires_permission(dependant):
            raise RuntimeError(f"Admin route {route.path} is missing a permission dependency.")


def create_app(app_settings: Settings = settings) -> FastAPI:
    configure_logging(app_settings.log_level, app_settings.log_format)
    is_development = app_settings.environment == "development"

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncGenerator[None, None]:
        verify_admin_routes_are_protected(application, app_settings.api_v1_prefix)
        yield

    application = FastAPI(
        title=app_settings.app_name,
        version="0.1.0",
        description="Savexa backend API",
        openapi_url=f"{app_settings.api_v1_prefix}/openapi.json",
        docs_url="/docs" if is_development else None,
        redoc_url="/redoc" if is_development else None,
        lifespan=lifespan,
    )

    register_exception_handlers(application)

    # Middleware added last runs first: RequestContext wraps everything so CSRF rejections,
    # CORS responses and 500s all carry a request ID and appear in the access log.
    application.add_middleware(CsrfOriginMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    application.add_middleware(RequestContextMiddleware)

    application.include_router(health_router)
    application.include_router(public_router, prefix=app_settings.api_v1_prefix)
    application.include_router(auth_router, prefix=app_settings.api_v1_prefix)
    application.include_router(admin_router, prefix=app_settings.api_v1_prefix)

    @application.get("/", include_in_schema=False)
    def root() -> dict[str, Any]:
        return {"data": {"message": "Savexa backend is running"}}

    return application


app = create_app()
