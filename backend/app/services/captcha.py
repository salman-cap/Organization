"""Optional captcha verification (decision D9). Off by default.

``CAPTCHA_PROVIDER`` selects ``none``, ``turnstile`` (Cloudflare) or ``hcaptcha``. Both providers
use the same server-side check: POST the secret and the visitor's token to a verification URL
and read ``success`` from the JSON answer. Any failure (no token, network error, bad answer)
counts as "not verified": the form then gets the same generic rejection as every other bot
signal.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from typing import Protocol

from app.core.config import settings

logger = logging.getLogger(__name__)

VERIFY_URLS = {
    "turnstile": "https://challenges.cloudflare.com/turnstile/v0/siteverify",
    "hcaptcha": "https://api.hcaptcha.com/siteverify",
}
TIMEOUT_SECONDS = 5


class CaptchaVerifier(Protocol):
    def verify(self, token: str | None, ip: str | None) -> bool: ...


class NullCaptcha:
    def verify(self, token: str | None, ip: str | None) -> bool:
        return True


class SiteverifyCaptcha:
    """Cloudflare Turnstile and hCaptcha share this request/response shape."""

    def __init__(self, provider: str, secret: str) -> None:
        self.url = VERIFY_URLS[provider]
        self.secret = secret

    def verify(self, token: str | None, ip: str | None) -> bool:
        if not token:
            return False
        fields = {"secret": self.secret, "response": token}
        if ip:
            fields["remoteip"] = ip
        request = urllib.request.Request(  # noqa: S310 - fixed https URLs from VERIFY_URLS
            self.url,
            data=urllib.parse.urlencode(fields).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
                answer = json.load(response)
        except Exception:  # noqa: BLE001 - fail closed, whatever went wrong
            logger.warning("Captcha verification request failed", exc_info=True)
            return False
        return isinstance(answer, dict) and answer.get("success") is True


def get_captcha() -> CaptchaVerifier:
    """FastAPI dependency (overridable in tests)."""
    provider = settings.captcha_provider
    secret = settings.captcha_secret_key
    if provider == "none":
        return NullCaptcha()
    if secret is None:
        raise RuntimeError(f"CAPTCHA_SECRET_KEY is required when CAPTCHA_PROVIDER={provider}.")
    return SiteverifyCaptcha(provider, secret.get_secret_value())
