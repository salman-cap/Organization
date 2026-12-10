from __future__ import annotations

from fastapi.testclient import TestClient
from httpx import Response

from app.core.config import settings


def login(client: TestClient, email: str, password: str) -> Response:
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def csrf_headers(client: TestClient) -> dict[str, str]:
    return {
        "origin": settings.allowed_origins[0],
        "x-csrf-token": client.cookies[settings.cookie_csrf_name],
    }
