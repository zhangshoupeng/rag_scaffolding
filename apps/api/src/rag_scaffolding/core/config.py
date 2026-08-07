from functools import lru_cache
from typing import Literal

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
    clamav_host: str | None = None
    clamav_port: int = 3310

    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = None
    oidc_redirect_uri: str = "http://localhost:8000/api/v1/auth/oidc/callback"
    frontend_url: str = "http://localhost:3000"

    otel_endpoint: str | None = None
    auto_create_schema: bool = True
    eager_tasks: bool = False
    max_upload_mb: int = 50
    crawl_max_pages: int = 100
    crawl_max_depth: int = 2


@lru_cache
def get_settings() -> Settings:
    return Settings()
