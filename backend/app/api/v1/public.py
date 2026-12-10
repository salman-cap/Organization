from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/public", tags=["public"])


@router.get("/site")
async def get_site() -> dict[str, object]:
    return {
        "data": {
            "name": "Savexa",
            "tagline": "Product design and engineering studio",
            "brand": {"primary_color": "#0f172a", "accent_color": "#14b8a6"},
            "contact": {"email": "hello@savexa.com", "phone": "+1234567890"},
        }
    }


@router.get("/health")
async def public_health() -> dict[str, str]:
    return {"status": "ok"}
