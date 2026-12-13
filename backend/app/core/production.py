"""Refuse to start in production with development defaults (plan §6, BE-9)."""

from __future__ import annotations

from app.core.config import Settings

_PLACEHOLDER_SECRETS = ("change-me", "changeme", "replace", "example", "secret-key")
_PRODUCTION_NAMES = ("prod", "production")


def is_production(app_settings: Settings) -> bool:
    return app_settings.environment.strip().lower() in _PRODUCTION_NAMES


def production_problems(app_settings: Settings) -> list[str]:
    """Human-readable configuration problems. Values are never included (they may be secrets)."""
    problems: list[str] = []
    secret = app_settings.jwt_secret_key.get_secret_value()
    if len(secret) < 32 or any(p in secret.lower() for p in _PLACEHOLDER_SECRETS):
        problems.append("JWT_SECRET_KEY must be a random value of at least 32 characters.")
    if "postgres:postgres@" in app_settings.database_url:
        problems.append("DATABASE_URL still uses the default database password.")
    if not app_settings.allowed_origins:
        problems.append("ALLOWED_ORIGINS must list the site and admin origins.")
    elif any(
        not o.startswith("https://") or "localhost" in o for o in app_settings.allowed_origins
    ):
        problems.append("ALLOWED_ORIGINS must contain only https origins (no '*', no localhost).")
    for name in ("frontend_base_url", "public_site_url"):
        if not str(getattr(app_settings, name)).startswith("https://"):
            problems.append(f"{name.upper()} must be an https URL.")
    if app_settings.captcha_provider != "none" and not (
        app_settings.captcha_secret_key and app_settings.captcha_site_key
    ):
        problems.append("CAPTCHA_SECRET_KEY and CAPTCHA_SITE_KEY are required with a provider.")
    if app_settings.storage_backend == "memory":
        problems.append("STORAGE_BACKEND=memory loses every upload on restart.")
    return problems


def verify_production_settings(app_settings: Settings) -> None:
    if not is_production(app_settings):
        return
    problems = production_problems(app_settings)
    if problems:
        raise RuntimeError("Unsafe production configuration:\n- " + "\n- ".join(problems))
