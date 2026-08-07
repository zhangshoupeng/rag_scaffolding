from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"), env_prefix="RAG_", extra="ignore"
    )

    env: Literal["development", "test", "production"] = "development"
    app_name: str = "RAG Scaffolding"
    api_prefix: str = "/api/v1"
    database_url: str = "sqlite+aiosqlite:///./rag.db"
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str = "development-secret-key-change-before-production"
    encryption_key: str | None = None
    access_token_minutes: int = 30
    session_cookie_name: str = "rag_session"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    s3_endpoint: str = "http://localhost:9000"
    s3_region: str = "us-east-1"
    s3_access_key: str = "rag"
    s3_secret_key: str = "rag-scaffolding"
    s3_bucket: str = "rag-documents"
    s3_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)
    s3_read_timeout_seconds: int = Field(default=30, ge=1, le=300)
    s3_max_attempts: int = Field(default=3, ge=1, le=10)
    clamav_host: str | None = None
    clamav_port: int = 3310

    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = None
    oidc_redirect_uri: str = "http://localhost:8000/api/v1/auth/oidc/callback"
    frontend_url: str = "http://localhost:3000"
    plugin_modules: list[str] = Field(default_factory=list)

    otel_endpoint: str | None = None
    auto_create_schema: bool = True
    eager_tasks: bool = False
    outbox_poll_seconds: float = Field(default=1.0, gt=0, le=60)
    outbox_batch_size: int = Field(default=100, ge=1, le=1000)
    outbox_retention_days: int = Field(default=7, ge=1, le=365)
    max_upload_mb: int = 50
    crawl_max_pages: int = 100
    crawl_max_depth: int = 2

    quota_members: int = Field(default=100, ge=0)
    quota_knowledge_bases: int = Field(default=100, ge=0)
    quota_documents: int = Field(default=10_000, ge=0)
    quota_rag_apps: int = Field(default=100, ge=0)
    quota_storage_bytes: int = Field(default=10 * 1024 * 1024 * 1024, ge=0)
    quota_chat_requests_per_minute: int = Field(default=120, ge=0)


_DEVELOPMENT_SECRET_KEYS = {
    "development-secret-key-change-before-production",
    "development-only-change-this-secret-key",
}


def validate_runtime_settings(settings: Settings) -> None:
    if settings.env != "production":
        return

    errors: list[str] = []
    if len(settings.secret_key) < 32 or settings.secret_key in _DEVELOPMENT_SECRET_KEYS:
        errors.append("RAG_SECRET_KEY must be a non-default value with at least 32 characters")
    if not settings.encryption_key:
        errors.append("RAG_ENCRYPTION_KEY is required")
    else:
        try:
            Fernet(settings.encryption_key.encode())
        except (TypeError, ValueError):
            errors.append("RAG_ENCRYPTION_KEY must be a valid Fernet key")
    if settings.database_url.startswith("sqlite"):
        errors.append("RAG_DATABASE_URL must use PostgreSQL")
    if settings.auto_create_schema:
        errors.append("RAG_AUTO_CREATE_SCHEMA must be false")
    if "*" in settings.cors_origins:
        errors.append("RAG_CORS_ORIGINS cannot contain '*' when credentials are enabled")
    if not settings.frontend_url.startswith("https://"):
        errors.append("RAG_FRONTEND_URL must use HTTPS")
    if bool(settings.oidc_issuer) != bool(settings.oidc_client_id):
        errors.append("RAG_OIDC_ISSUER and RAG_OIDC_CLIENT_ID must be configured together")

    if errors:
        raise RuntimeError("Invalid production configuration: " + "; ".join(errors))


@lru_cache
def get_settings() -> Settings:
    return Settings()
