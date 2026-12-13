from __future__ import annotations

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = Field(default="Savexa Backend")
    environment: str = Field(default="development")
    api_v1_prefix: str = Field(default="/api/v1")
    log_level: str = Field(default="INFO", pattern=r"^(?i)(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")
    log_format: str = Field(default="json", pattern=r"^(json|text)$")
    database_url: str = Field(
        default="postgresql+psycopg://postgres:postgres@localhost:5432/savexa"
    )
    jwt_secret_key: SecretStr = Field(default=SecretStr("change-me-in-production"))
    jwt_algorithm: str = Field(default="HS256")
    jwt_access_token_expiry_minutes: int = Field(default=15)
    jwt_refresh_token_expiry_days: int = Field(default=7)
    jwt_refresh_token_max_age_days: int = Field(default=30)
    cookie_access_name: str = Field(default="sx_at")
    cookie_refresh_name: str = Field(default="sx_rt")
    cookie_csrf_name: str = Field(default="sx_csrf")
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:5174"]
    )
    login_lockout_threshold: int = Field(default=5, ge=1)
    login_lockout_base_seconds: int = Field(default=60, ge=1)
    login_rate_limit_attempts: int = Field(default=10, ge=1)
    login_rate_limit_window_seconds: int = Field(default=60, ge=1)
    # Base URL of the *admin* app: invitation and password-reset links point at its
    # /accept-invite and /reset-password routes.
    frontend_base_url: str = Field(default="http://localhost:5174")
    smtp_host: str | None = None
    smtp_port: int = Field(default=587)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from_email: str | None = None
    smtp_use_tls: bool = True

    # Media storage (plan §7). Private keys (``private/...``) live under a separate root that is
    # never served by the public media route.
    storage_backend: str = Field(default="local", pattern=r"^(local|memory)$")
    media_root: str = Field(default="storage/public")
    private_media_root: str = Field(default="storage/private")
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1)
    max_image_pixels: int = Field(default=40_000_000, ge=1)
    # Inquiries (plan BE-7)
    inquiry_ip_burst_per_minute: int = Field(default=10, ge=1)  # all attempts, in-process
    inquiry_ip_limit_per_hour: int = Field(default=10, ge=1)  # accepted, from the database
    inquiry_email_limit_per_hour: int = Field(default=3, ge=1)
    inquiry_min_fill_seconds: int = Field(default=3, ge=0)
    inquiry_form_token_max_age_seconds: int = Field(default=86400, ge=60)
    inquiry_spam_reject_score: int = Field(default=60, ge=1)
    inquiry_dedupe_hours: int = Field(default=24, ge=1)
    inquiry_max_attachment_bytes: int = Field(default=5 * 1024 * 1024, ge=1)
    inquiry_notification_email: str | None = None
    # None = keep inquiries forever. Retention policy is still to be agreed (plan §6).
    inquiry_retention_days: int | None = Field(default=None, ge=1)
    captcha_provider: str = Field(default="none", pattern=r"^(none|turnstile|hcaptcha)$")
    captcha_secret_key: SecretStr | None = None
    captcha_site_key: str | None = None  # public; the frontend renders the widget with it
    # Largest body accepted outside the two upload routes (which use their own caps).
    max_request_body_bytes: int = Field(default=1024 * 1024, ge=1)
    # Public API hardening (plan BE-9). 0 disables the read limit.
    public_read_limit_per_minute: int = Field(default=300, ge=0)
    rate_limit_exempt_ips: list[str] = Field(default_factory=list)  # e.g. an SSR server
    # Called after publicly visible content changes (only needed for a prerendered site, D1).
    rebuild_webhook_url: str | None = None
    rebuild_webhook_token: SecretStr | None = None
    # Public website origin: used for absolute links in the RSS feed and sitemap data.
    public_site_url: str = Field(default="http://localhost:5173")

    @field_validator("rebuild_webhook_url")
    @classmethod
    def _http_only(cls, value: str | None) -> str | None:
        if value and not value.startswith(("http://", "https://")):
            raise ValueError("must be an http(s) URL")
        return value or None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()
