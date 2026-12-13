"""Contract Freezes 1-3: the frozen slices of the API must not drift silently."""

from __future__ import annotations

import json

import pytest

from app.api.contract import FREEZES, contract_subset
from app.main import app
from scripts.export_openapi import contract_path


@pytest.mark.parametrize("freeze", sorted(FREEZES))
def test_frozen_openapi_contract_is_unchanged(freeze: int) -> None:
    current = contract_subset(app.openapi(), freeze)
    frozen = json.loads(contract_path(freeze).read_text(encoding="utf-8"))
    assert current == frozen, (
        f"Contract Freeze {freeze} changed. If this is intentional, run "
        "`python -m scripts.export_openapi --contract` and commit the updated snapshots."
    )


def _frozen(freeze: int) -> dict[str, dict[str, object]]:
    document: dict[str, dict[str, object]] = json.loads(
        contract_path(freeze).read_text(encoding="utf-8")
    )
    return document


def test_freeze_1_covers_the_expected_surface() -> None:
    frozen = _frozen(1)
    assert "/api/v1/public/projects/{slug}" in frozen["paths"]
    assert "/api/v1/admin/case-studies/{item_id}/results/{result_id}/verify" in frozen["paths"]
    assert {"PublicProject", "PublicCaseStudy", "PublicService"} <= set(frozen["schemas"])
    # nothing internal may appear in a public schema
    public_fields = json.dumps(
        {k: v for k, v in frozen["schemas"].items() if k.startswith("Public")}
    )
    assert "client_name" not in public_fields
    assert "evidence_note" not in public_fields


def test_freeze_2_covers_catalogue_and_content() -> None:
    frozen = _frozen(2)
    assert {
        "/api/v1/public/products",
        "/api/v1/public/blog/posts",
        "/api/v1/public/blog/feed.xml",
        "/api/v1/public/ongoing",
        "/api/v1/public/seo/urls",
        "/api/v1/admin/blog/posts",
        "/api/v1/admin/testimonials/{item_id}/approve",
    } <= set(frozen["paths"])
    assert {"PublicProduct", "PublicBlogPost", "ProductAdmin", "BlogPostAdmin"} <= set(
        frozen["schemas"]
    )


def test_freeze_3_covers_inquiries_and_hides_internal_fields() -> None:
    frozen = _frozen(3)
    assert {
        "/api/v1/public/inquiries",
        "/api/v1/public/inquiries/form-token",
        "/api/v1/admin/inquiries/{inquiry_id}/attachments/{attachment_id}",
    } <= set(frozen["paths"])
    assert {"InquiryDetail", "InquirySummary", "InquiryReceipt"} <= set(frozen["schemas"])
    exposed = json.dumps(frozen["schemas"]["InquiryDetail"])
    assert "ip_hash" not in exposed and "storage_key" not in exposed
