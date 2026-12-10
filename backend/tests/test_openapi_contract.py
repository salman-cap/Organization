"""Contract Freeze 1: the services/projects/case-studies/technologies API must not drift."""

from __future__ import annotations

import json

from app.api.contract import contract_subset
from app.main import app
from scripts.export_openapi import CONTRACT_PATH


def test_frozen_openapi_contract_is_unchanged() -> None:
    current = contract_subset(app.openapi())
    frozen = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    assert current == frozen, (
        "The frozen API contract changed. If this is intentional, run "
        "`python -m scripts.export_openapi --contract` and commit the updated snapshot."
    )


def test_contract_covers_the_expected_surface() -> None:
    frozen = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    paths = set(frozen["paths"])
    assert "/api/v1/public/projects/{slug}" in paths
    assert "/api/v1/admin/case-studies/{item_id}/results/{result_id}/verify" in paths
    assert {"PublicProject", "PublicCaseStudy", "PublicService"} <= set(frozen["schemas"])
    # nothing internal may appear in a public schema
    public_fields = json.dumps(
        {k: v for k, v in frozen["schemas"].items() if k.startswith("Public")}
    )
    assert "client_name" not in public_fields
    assert "evidence_note" not in public_fields
