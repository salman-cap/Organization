"""BE-10: the committed API snapshot and reference stay current, and the breaking-change
checker notices what it claims to."""

from __future__ import annotations

import copy
import json
from typing import Any

from app.main import app
from scripts.check_openapi_breaking import breaking_changes
from scripts.export_openapi import SNAPSHOT_PATH, dump
from scripts.generate_api_docs import OUTPUT, render


def test_openapi_snapshot_is_current() -> None:
    assert json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8")) == json.loads(
        dump(app.openapi())
    ), "Run `python -m scripts.export_openapi --snapshot` and commit docs/openapi.json."


def test_api_reference_is_current() -> None:
    assert (
        OUTPUT.read_text(encoding="utf-8") == render()
    ), "Run `python -m scripts.generate_api_docs` and commit the result."


def test_breaking_change_checker() -> None:
    old: dict[str, Any] = json.loads(dump(app.openapi()))
    assert breaking_changes(old, old) == []

    new = copy.deepcopy(old)
    del new["paths"]["/api/v1/public/projects/{slug}"]
    del new["components"]["schemas"]["PublicService"]["properties"]["name"]
    create = new["components"]["schemas"]["ServiceCreate"]
    create["required"] = [*create["required"], "summary"]
    new["paths"]["/api/v1/public/new-thing"] = {"get": {}}  # additions are fine

    found = breaking_changes(old, new)
    assert any("GET /api/v1/public/projects/{slug}: endpoint removed" == p for p in found)
    assert any("response field removed: data.name" in p for p in found)
    assert any("request field now required: summary" in p for p in found)
    assert not any("new-thing" in p for p in found)
