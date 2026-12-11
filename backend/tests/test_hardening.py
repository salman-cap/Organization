"""BE-9: headers, compression, conditional requests, rate limits, production checks,
and the publish-event hook."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, settings
from app.core.production import production_problems, verify_production_settings
from app.main import create_app
from app.services import content_version
from tests.factories import make_project
from tests.helpers import csrf_headers, login

SAFE = {
    "environment": "production",
    "jwt_secret_key": SecretStr("k9" * 24),
    "database_url": "postgresql+psycopg://savexa:str0ng@db:5432/savexa",
    "allowed_origins": ["https://savexa.com", "https://admin.savexa.com"],
    "frontend_base_url": "https://admin.savexa.com",
    "public_site_url": "https://savexa.com",
    "storage_backend": "local",
}


def admin(client: TestClient) -> TestClient:
    assert login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    return client


def call(client: TestClient, method: str, url: str, **kw: Any):
    return client.request(method, f"/api/v1{url}", headers=csrf_headers(client), **kw)


def version(client: TestClient) -> str:
    return str(client.get("/api/v1/public/site").json()["data"]["content_version"])


# ------------------------------------------------------------------------------- headers


@pytest.mark.parametrize(
    "url",
    [
        "/health",
        "/api/v1/public/site",
        "/api/v1/public/projects",
        "/api/v1/public/nope",
        "/api/v1/admin/services",  # 401
        "/api/v1/public/media/media/missing.png",
    ],
)
def test_security_headers_on_every_response(client: TestClient, url: str) -> None:
    headers = client.get(url).headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["permissions-policy"]
    assert headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in headers["content-security-policy"]
    assert "strict-transport-security" not in headers  # production only


def test_private_responses_are_not_cacheable(client: TestClient) -> None:
    for url in ("/api/v1/admin/services", "/api/v1/auth/me", "/api/v1/public/inquiries/form-token"):
        assert client.get(url).headers["cache-control"] == "no-store", url


def test_large_responses_are_gzipped(client: TestClient) -> None:
    admin(client)
    for i in range(8):
        assert call(client, "POST", "/admin/services", json={"name": f"S{i}"}).status_code == 201
    response = client.get("/api/v1/admin/services", headers={"accept-encoding": "gzip"})
    assert response.headers["content-encoding"] == "gzip"
    assert len(response.json()["data"]) == 8


@pytest.mark.parametrize(
    "url",
    [
        "/api/v1/public/site",
        "/api/v1/public/services",
        "/api/v1/public/projects",
        "/api/v1/public/blog/posts",
        "/api/v1/public/blog/feed.xml",
        "/api/v1/public/seo/urls",
        "/api/v1/public/ongoing",
    ],
)
def test_conditional_requests_return_304(client: TestClient, url: str) -> None:
    first = client.get(url)
    assert first.status_code == 200, url
    etag = first.headers["etag"]
    assert "max-age=60" in first.headers["cache-control"]
    for header in (etag, f'"other", {etag}', etag.removeprefix("W/"), "*"):
        again = client.get(url, headers={"if-none-match": header})
        assert again.status_code == 304 and again.content == b"", header
    assert client.get(url, headers={"if-none-match": '"stale"'}).status_code == 200


# ----------------------------------------------------------------------------- rate limit


def test_public_reads_are_limited_per_ip(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "public_read_limit_per_minute", 3)
    statuses = [client.get("/api/v1/public/services").status_code for _ in range(5)]
    assert statuses == [200, 200, 200, 429, 429]
    limited = client.get("/api/v1/public/services")
    assert limited.headers["retry-after"] == "60"
    assert limited.json()["error"]["code"] == "rate_limited"
    assert limited.headers["x-content-type-options"] == "nosniff"
    assert limited.headers["x-request-id"]
    # Media, health and non-public routes are not counted against it.
    assert client.get("/api/v1/public/health").status_code == 200
    assert client.get("/health").status_code == 200


def test_read_limit_can_be_disabled(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "public_read_limit_per_minute", 0)
    assert {client.get("/api/v1/public/services").status_code for _ in range(10)} == {200}


# ----------------------------------------------------------------------------- production


def test_safe_production_settings_pass_and_disable_docs() -> None:
    app_settings = Settings(_env_file=None, **SAFE)  # type: ignore[call-arg, arg-type]
    assert production_problems(app_settings) == []
    client = TestClient(create_app(app_settings))
    assert client.get("/docs").status_code == 404
    assert client.get("/api/v1/openapi.json").status_code == 404
    assert client.get("/health").headers["strict-transport-security"]


@pytest.mark.parametrize(
    "override",
    [
        {"jwt_secret_key": SecretStr("change-me-in-production")},
        {"jwt_secret_key": SecretStr("short")},
        {"database_url": "postgresql+psycopg://postgres:postgres@db/savexa"},
        {"allowed_origins": ["*"]},
        {"allowed_origins": []},
        {"allowed_origins": ["http://savexa.com"]},
        {"public_site_url": "http://savexa.com"},
        {"storage_backend": "memory"},
    ],
)
def test_unsafe_production_settings_refuse_to_start(override: dict[str, Any]) -> None:
    app_settings = Settings(_env_file=None, **{**SAFE, **override})
    with pytest.raises(RuntimeError, match="Unsafe production configuration") as caught:
        create_app(app_settings)
    secret = app_settings.jwt_secret_key.get_secret_value()
    assert secret not in str(caught.value)


def test_development_is_not_validated() -> None:
    verify_production_settings(Settings(_env_file=None, environment="development"))  # type: ignore[call-arg]


def test_webhook_url_must_be_http() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, rebuild_webhook_url="file:///etc/passwd")  # type: ignore[call-arg]


# --------------------------------------------------------------------------- publish hook


@pytest.fixture
def announced(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(content_version, "notify", calls.append)
    return calls


def test_content_version_changes_only_for_public_changes(
    client: TestClient, session_factory: sessionmaker[Session], announced: list[str]
) -> None:
    admin(client)
    announced.clear()
    start = version(client)

    created = call(client, "POST", "/admin/services", json={"name": "Audit"})
    service = created.json()["data"]
    assert version(client) == start  # a draft is not public
    assert announced == []

    url = f"/admin/services/{service['id']}"
    assert call(client, "PATCH", url, json={"summary": "x"}).status_code == 200
    assert version(client) == start
    assert call(client, "POST", f"{url}/publish").status_code == 200
    published = version(client)
    assert published != start and announced == [published]

    assert call(client, "PATCH", url, json={"summary": "y"}).status_code == 200
    edited = version(client)
    assert edited != published

    assert call(client, "POST", f"{url}/unpublish").status_code == 200
    assert version(client) != edited
    assert announced[-1] == version(client)


def test_settings_change_announces_but_logins_and_inquiries_do_not(
    client: TestClient, announced: list[str]
) -> None:
    start = version(client)
    admin(client)
    assert announced == [] and version(client) == start
    assert call(client, "PUT", "/admin/settings/company", json={"name": "New"}).status_code == 200
    assert len(announced) == 1 and version(client) == announced[0]


def test_rolled_back_changes_are_not_announced(
    session_factory: sessionmaker[Session], client: TestClient, announced: list[str]
) -> None:
    with session_factory() as session:
        make_project(session, publication_state="published", published_at=datetime.now(UTC))
        session.rollback()
        session.commit()
    assert announced == []


def test_webhook_failure_is_swallowed(caplog: pytest.LogCaptureFixture) -> None:
    content_version._post("http://127.0.0.1:1/hook", "1", "token")
    assert "Rebuild webhook failed" in caplog.text
    assert "token" not in caplog.text.replace("Rebuild webhook", "")
