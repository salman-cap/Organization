"""The frozen slices of the OpenAPI document ("Contract Freezes" 1-3, plan BE-5 to BE-7).

The frontends build against these paths and schemas. ``tests/test_openapi_contract.py``
fails when they change, so a change is always deliberate: regenerate the snapshot with
``python -m scripts.export_openapi --contract`` and review the diff.
"""

from __future__ import annotations

from typing import Any

# Freeze 1 (BE-5): services, projects, case studies, technologies.
# Freeze 2 (BE-6): products, updates, blog, testimonials, team, ongoing, feeds.
# Freeze 3 (BE-7): inquiries.
FREEZES: dict[int, tuple[str, ...]] = {
    1: (
        "/api/v1/public/services",
        "/api/v1/public/projects",
        "/api/v1/public/project-categories",
        "/api/v1/public/case-studies",
        "/api/v1/public/technologies",
        "/api/v1/public/preview",
        "/api/v1/admin/services",
        "/api/v1/admin/projects",
        "/api/v1/admin/case-studies",
        "/api/v1/admin/technologies",
        "/api/v1/admin/project-categories",
    ),
    2: (
        "/api/v1/public/products",
        "/api/v1/public/updates",
        "/api/v1/public/blog",
        "/api/v1/public/testimonials",
        "/api/v1/public/team",
        "/api/v1/public/ongoing",
        "/api/v1/public/seo",
        "/api/v1/admin/products",
        "/api/v1/admin/updates",
        "/api/v1/admin/blog",
        "/api/v1/admin/tags",
        "/api/v1/admin/testimonials",
        "/api/v1/admin/team",
    ),
    3: (
        "/api/v1/public/inquiries",
        "/api/v1/admin/inquiries",
    ),
}


def _refs(node: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                found.add(value.rsplit("/", 1)[-1])
            else:
                found |= _refs(value)
    elif isinstance(node, list):
        for value in node:
            found |= _refs(value)
    return found


def contract_subset(document: dict[str, Any], freeze: int = 1) -> dict[str, Any]:
    prefixes = FREEZES[freeze]
    paths = {path: item for path, item in document["paths"].items() if path.startswith(prefixes)}
    schemas: dict[str, Any] = document.get("components", {}).get("schemas", {})
    needed: set[str] = set()
    pending = _refs(paths)
    while pending:
        name = pending.pop()
        if name in needed or name not in schemas:
            continue
        needed.add(name)
        pending |= _refs(schemas[name])
    return {"paths": paths, "schemas": {name: schemas[name] for name in sorted(needed)}}
