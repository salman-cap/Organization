"""D9: Turnstile and hCaptcha adapters (the network is faked)."""

from __future__ import annotations

import io
import json
import urllib.parse
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings, settings
from app.core.production import production_problems
from app.services import captcha


class FakeResponse(io.BytesIO):
    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


@pytest.fixture
def network(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"answer": {"success": True}, "calls": [], "error": None}

    def fake_urlopen(request: Any, timeout: int) -> FakeResponse:
        state["calls"].append(
            (request.full_url, urllib.parse.parse_qs(request.data.decode()), timeout)
        )
        if state["error"]:
            raise state["error"]
        return FakeResponse(json.dumps(state["answer"]).encode())

    monkeypatch.setattr(captcha.urllib.request, "urlopen", fake_urlopen)
    return state


@pytest.mark.parametrize("provider", ["turnstile", "hcaptcha"])
def test_adapter_posts_secret_token_and_ip(provider: str, network: dict[str, Any]) -> None:
    verifier = captcha.SiteverifyCaptcha(provider, "s3cret")
    assert verifier.verify("visitor-token", "203.0.113.5") is True
    url, fields, timeout = network["calls"][0]
    assert url == captcha.VERIFY_URLS[provider] and url.startswith("https://")
    assert fields == {
        "secret": ["s3cret"],
        "response": ["visitor-token"],
        "remoteip": ["203.0.113.5"],
    }
    assert timeout == captcha.TIMEOUT_SECONDS


def test_adapter_fails_closed(network: dict[str, Any]) -> None:
    verifier = captcha.SiteverifyCaptcha("turnstile", "s")
    assert verifier.verify(None, "1.2.3.4") is False and network["calls"] == []  # no request
    assert verifier.verify("", None) is False
    network["answer"] = {"success": False, "error-codes": ["invalid-input-response"]}
    assert verifier.verify("t", None) is False
    network["answer"] = {"success": "true"}  # only a real boolean counts
    assert verifier.verify("t", None) is False
    network["answer"] = ["unexpected"]
    assert verifier.verify("t", None) is False
    network["error"] = TimeoutError("slow")
    assert verifier.verify("t", None) is False
    assert "remoteip" not in network["calls"][0][1]  # no address, none sent


def test_provider_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    assert isinstance(captcha.get_captcha(), captcha.NullCaptcha)
    monkeypatch.setattr(settings, "captcha_provider", "hcaptcha")
    with pytest.raises(RuntimeError, match="CAPTCHA_SECRET_KEY"):
        captcha.get_captcha()
    monkeypatch.setattr(settings, "captcha_secret_key", SecretStr("k"))
    chosen = captcha.get_captcha()
    assert isinstance(chosen, captcha.SiteverifyCaptcha)
    assert chosen.url == captcha.VERIFY_URLS["hcaptcha"]


def test_unknown_provider_is_refused() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, captcha_provider="recaptcha")  # type: ignore[call-arg]


def test_public_site_announces_the_widget_only_when_configured(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert client.get("/api/v1/public/site").json()["data"]["captcha"] is None
    monkeypatch.setattr(settings, "captcha_provider", "turnstile")
    monkeypatch.setattr(settings, "captcha_site_key", "0xSITEKEY")
    site = client.get("/api/v1/public/site").json()["data"]
    assert site["captcha"] == {"provider": "turnstile", "site_key": "0xSITEKEY"}
    assert "secret" not in json.dumps(site).lower()


def test_form_is_rejected_generically_when_the_provider_says_no(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, network: dict[str, Any]
) -> None:
    monkeypatch.setattr(settings, "inquiry_min_fill_seconds", 0)
    monkeypatch.setattr(settings, "captcha_provider", "turnstile")
    monkeypatch.setattr(settings, "captcha_secret_key", SecretStr("k"))
    token = client.get("/api/v1/public/inquiries/form-token").json()["data"]["form_token"]
    form = {
        "full_name": "Ada Lovelace",
        "email": "ada@example.com",
        "project_type": "other",
        "description": "We need a new customer portal with invoicing and reporting.",
        "consent": "true",
        "form_token": token,
        "captcha_token": "visitor-token",
    }
    network["answer"] = {"success": False}
    refused = client.post("/api/v1/public/inquiries", data=form)
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "submission_rejected"
    network["answer"] = {"success": True}
    assert client.post("/api/v1/public/inquiries", data=form).status_code == 201


def test_production_requires_keys_with_a_provider() -> None:
    base: dict[str, Any] = {
        "environment": "production",
        "jwt_secret_key": SecretStr("k9" * 24),
        "database_url": "postgresql+psycopg://savexa:str0ng@db:5432/savexa",
        "allowed_origins": ["https://savexa.com"],
        "frontend_base_url": "https://admin.savexa.com",
        "public_site_url": "https://savexa.com",
        "captcha_provider": "turnstile",
    }
    assert any("CAPTCHA" in p for p in production_problems(Settings(_env_file=None, **base)))
    base.update(captcha_secret_key=SecretStr("k"), captcha_site_key="site")
    assert production_problems(Settings(_env_file=None, **base)) == []
