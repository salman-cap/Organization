"""The frozen slice of the OpenAPI document ("Contract Freeze 1", plan BE-5).

The frontends build against these paths and schemas. ``tests/test_openapi_contract.py``
fails when they change, so a change is always deliberate: regenerate the snapshot with
``python -m scripts.export_openapi --contract`` and review the diff.
"""

from __future__ import annotations

from typing import Any

FROZEN_PREFIXES = (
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
)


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


def contract_subset(document: dict[str, Any]) -> dict[str, Any]:
    paths = {
        path: item for path, item in document["paths"].items() if path.startswith(FROZEN_PREFIXES)
    }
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
