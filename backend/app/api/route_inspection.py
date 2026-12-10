"""Introspection helpers for the route table.

Used by the startup guard (every admin route must require authentication and a permission)
and by the permission-matrix tests. Since FastAPI 0.16x, ``app.routes`` holds opaque
"included router" wrappers rather than the individual routes, so walking it directly finds
nothing; ``fastapi.routing.iter_route_contexts`` is the supported way to get every route
with its full path and dependency tree.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts

from app.api.deps import current_user


def iter_api_routes(application: FastAPI) -> Iterator[Any]:
    """Every endpoint route (not docs/static) with ``.path``, ``.methods`` and ``.dependant``."""
    for context in iter_route_contexts(application.routes):
        if isinstance(context.original_route, APIRoute) and context.path is not None:
            yield context


def requires_authentication(dependant: Any) -> bool:
    for dependency in getattr(dependant, "dependencies", []):
        if dependency.call is current_user or requires_authentication(dependency):
            return True
    return False


def requires_permission(dependant: Any) -> bool:
    for dependency in getattr(dependant, "dependencies", []):
        if getattr(dependency.call, "__required_permission__", None):
            return True
        if requires_permission(dependency):
            return True
    return False


def required_permissions(dependant: Any) -> set[str]:
    """Every permission key a route demands (normally exactly one)."""
    found: set[str] = set()
    for dependency in getattr(dependant, "dependencies", []):
        permission = getattr(dependency.call, "__required_permission__", None)
        if permission:
            found.add(permission)
        found |= required_permissions(dependency)
    return found


def admin_routes(application: FastAPI, api_prefix: str) -> list[Any]:
    admin_prefix = f"{api_prefix}/admin"
    return [route for route in iter_api_routes(application) if route.path.startswith(admin_prefix)]


def verify_admin_routes_are_protected(application: FastAPI, api_prefix: str) -> None:
    """Fail fast if any admin route lacks authentication or a permission dependency."""
    routes = admin_routes(application, api_prefix)
    if not routes:
        # Fail closed: finding nothing means the introspection broke (e.g. a framework
        # upgrade changed the route table), not that the admin API is safely empty.
        raise RuntimeError(
            "No admin routes were found; refusing to start without verifying route protection."
        )
    for route in routes:
        if not requires_authentication(route.dependant):
            raise RuntimeError(f"Admin route {route.path} is missing authentication.")
        if not requires_permission(route.dependant):
            raise RuntimeError(f"Admin route {route.path} is missing a permission dependency.")
