"""Optional captcha adapter. The default accepts everything; a provider (Turnstile,
hCaptcha, ...) is added by implementing :class:`CaptchaVerifier` and selecting it in config."""

from __future__ import annotations

from typing import Protocol


class CaptchaVerifier(Protocol):
    def verify(self, token: str | None, ip: str | None) -> bool: ...


class NullCaptcha:
    def verify(self, token: str | None, ip: str | None) -> bool:
        return True


def get_captcha() -> CaptchaVerifier:
    """FastAPI dependency (overridable in tests)."""
    return NullCaptcha()
