"""Report breaking differences between two OpenAPI documents (plan BE-10).

python -m scripts.check_openapi_breaking OLD.json NEW.json     # exit 1 if anything broke

Breaking: a removed path or method; a removed or newly required parameter; a newly required
request field or a removed one; a removed or retyped response field. Additions are fine.
Endpoints that return untyped dictionaries have no field list to compare, so only their
paths, methods and inputs are covered.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

METHODS = ("get", "post", "put", "patch", "delete")


def _resolve(document: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """Follow ``$ref`` and unwrap ``X | None``."""
    while True:
        if "$ref" in schema:
            schema = document["components"]["schemas"][schema["$ref"].rsplit("/", 1)[-1]]
            continue
        options = [o for o in schema.get("anyOf", []) if o.get("type") != "null"]
        if len(options) == 1:
            schema = options[0]
            continue
        return schema


def _fields(
    document: dict[str, Any], schema: dict[str, Any], prefix: str = "", seen: tuple[int, ...] = ()
) -> dict[str, tuple[str, bool]]:
    """Flatten to {dotted name: (type, required)}."""
    schema = _resolve(document, schema)
    if id(schema) in seen:
        return {}
    seen = (*seen, id(schema))
    if schema.get("type") == "array":
        return _fields(document, schema.get("items", {}), f"{prefix}[]", seen)
    found: dict[str, tuple[str, bool]] = {}
    required = set(schema.get("required", []))
    for name, child in schema.get("properties", {}).items():
        path = f"{prefix}.{name}" if prefix else name
        found[path] = (str(_resolve(document, child).get("type", "any")), name in required)
        found.update(_fields(document, child, path, seen))
    return found


def _body_fields(document: dict[str, Any], holder: dict[str, Any]) -> dict[str, tuple[str, bool]]:
    found: dict[str, tuple[str, bool]] = {}
    for media in holder.get("content", {}).values():
        found.update(_fields(document, media.get("schema", {})))
    return found


def _compare_operation(
    old_doc: dict[str, Any], new_doc: dict[str, Any], old: dict[str, Any], new: dict[str, Any]
) -> list[str]:
    problems: list[str] = []
    old_params = {(p["in"], p["name"]): p for p in old.get("parameters", [])}
    new_params = {(p["in"], p["name"]): p for p in new.get("parameters", [])}
    problems += [f"parameter removed: {name}" for _, name in old_params.keys() - new_params]
    problems += [
        f"parameter now required: {key[1]}"
        for key, param in new_params.items()
        if param.get("required") and not old_params.get(key, {}).get("required")
    ]

    old_request = _body_fields(old_doc, old.get("requestBody", {}))
    new_request = _body_fields(new_doc, new.get("requestBody", {}))
    problems += [f"request field removed: {n}" for n in old_request.keys() - new_request]
    problems += [
        f"request field now required: {n}"
        for n, (_, required) in new_request.items()
        if required and not old_request.get(n, ("", False))[1]
    ]

    for status, response in old.get("responses", {}).items():
        if not status.startswith("2"):
            continue
        if status not in new.get("responses", {}):
            problems.append(f"response status removed: {status}")
            continue
        before = _body_fields(old_doc, response)
        after = _body_fields(new_doc, new["responses"][status])
        problems += [f"response field removed: {n}" for n in before.keys() - after]
        problems += [
            f"response field retyped: {n}"
            for n in before.keys() & after.keys()
            if before[n][0] != after[n][0]
        ]
    return problems


def breaking_changes(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for path, item in old["paths"].items():
        for method in METHODS:
            if method not in item:
                continue
            label = f"{method.upper()} {path}"
            current = new["paths"].get(path, {}).get(method)
            if current is None:
                problems.append(f"{label}: endpoint removed")
                continue
            found = _compare_operation(old, new, item[method], current)
            problems += [f"{label}: {p}" for p in sorted(found)]
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: python -m scripts.check_openapi_breaking OLD.json NEW.json")
        return 2
    old, new = (json.loads(Path(p).read_text(encoding="utf-8")) for p in argv[1:])
    problems = breaking_changes(old, new)
    for problem in problems:
        print(f"BREAKING {problem}")
    print(f"{len(problems)} breaking change(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
