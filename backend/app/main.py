from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.api.health import router as health_router
from app.api.route_inspection import verify_admin_routes_are_protected
from app.api.v1.admin import router as admin_router
from app.api.v1.admin_audit import router as admin_audit_router
from app.api.v1.admin_catalog import routers as admin_catalog_routers
from app.api.v1.admin_content import routers as admin_content_routers
from app.api.v1.admin_dashboard import router as admin_dashboard_router
from app.api.v1.admin_inquiries import router as admin_inquiries_router
from app.api.v1.admin_media import router as admin_media_router
from app.api.v1.admin_settings import router as admin_settings_router
from app.api.v1.auth import router as auth_router
from app.api.v1.public import router as public_router
from app.api.v1.public_catalog import router as public_catalog_router
from app.api.v1.public_content import router as public_content_router
from app.api.v1.public_inquiries import router as public_inquiries_router
from app.core.config import Settings, settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.production import is_production, verify_production_settings
from app.middleware.body_limit import BodySizeLimitMiddleware
from app.middleware.csrf import CsrfOriginMiddleware
from app.middleware.public_rate_limit import PublicReadRateLimitMiddleware
from app.middleware.request_context import REQUEST_ID_HEADER, RequestContextMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.services import content_version


def create_app(app_settings: Settings = settings) -> FastAPI:
    configure_logging(app_settings.log_level, app_settings.log_format)
    verify_production_settings(app_settings)
    content_version.register()
    is_development = app_settings.environment == "development"

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncGenerator[None, None]:
        verify_admin_routes_are_protected(application, app_settings.api_v1_prefix)
        yield

    application = FastAPI(
        title=app_settings.app_name,
        version="0.1.0",
        description="Savexa backend API",
        openapi_url=(
            None if is_production(app_settings) else f"{app_settings.api_v1_prefix}/openapi.json"
        ),
        docs_url="/docs" if is_development else None,
        redoc_url="/redoc" if is_development else None,
        lifespan=lifespan,
    )

    register_exception_handlers(application)

    # Middleware added last runs first: RequestContext wraps everything so CSRF rejections,
    # CORS responses and 500s all carry a request ID and appear in the access log.
    application.add_middleware(BodySizeLimitMiddleware, app_settings=app_settings)
    application.add_middleware(CsrfOriginMiddleware)
    application.add_middleware(PublicReadRateLimitMiddleware, app_settings=app_settings)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    application.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)
    application.add_middleware(RequestContextMiddleware)
    application.add_middleware(
        SecurityHeadersMiddleware,
        hsts=is_production(app_settings),
        private_prefixes=tuple(
            f"{app_settings.api_v1_prefix}/{area}" for area in ("admin", "auth", "public/inquiries")
        ),
    )

    application.include_router(health_router)
    application.include_router(public_router, prefix=app_settings.api_v1_prefix)
    application.include_router(public_content_router, prefix=app_settings.api_v1_prefix)
    application.include_router(public_catalog_router, prefix=app_settings.api_v1_prefix)
    application.include_router(public_inquiries_router, prefix=app_settings.api_v1_prefix)
    application.include_router(auth_router, prefix=app_settings.api_v1_prefix)
    application.include_router(admin_router, prefix=app_settings.api_v1_prefix)
    application.include_router(admin_media_router, prefix=app_settings.api_v1_prefix)
    application.include_router(admin_inquiries_router, prefix=app_settings.api_v1_prefix)
    for operations_router in (admin_dashboard_router, admin_settings_router, admin_audit_router):
        application.include_router(operations_router, prefix=app_settings.api_v1_prefix)
    for content_router in [*admin_content_routers, *admin_catalog_routers]:
        application.include_router(content_router, prefix=app_settings.api_v1_prefix)

    @application.get("/", include_in_schema=False)
    def root() -> dict[str, Any]:
        return {"data": {"message": "Savexa backend is running"}}

    return application


app = create_app()
