from __future__ import annotations

from pydantic import Field, SecretStr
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
    # Public website origin: used for absolute links in the RSS feed and sitemap data.
    public_site_url: str = Field(default="http://localhost:5173")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()
