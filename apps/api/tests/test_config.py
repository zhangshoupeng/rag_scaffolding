import pytest
from cryptography.fernet import Fernet

from rag_scaffolding.core.config import Settings, validate_runtime_settings


def test_development_configuration_allows_local_defaults() -> None:
    validate_runtime_settings(Settings())


def test_production_configuration_rejects_unsafe_defaults() -> None:
    with pytest.raises(RuntimeError) as exc_info:
        validate_runtime_settings(
            Settings(
                env="production",
                secret_key="development-secret-key-change-before-production",
            )
        )

    message = str(exc_info.value)
    assert "RAG_SECRET_KEY" in message
    assert "RAG_ENCRYPTION_KEY" in message
    assert "RAG_DATABASE_URL" in message
    assert "RAG_AUTO_CREATE_SCHEMA" in message
    assert "RAG_FRONTEND_URL" in message


def test_production_configuration_accepts_explicit_secure_values() -> None:
    settings = Settings(
        env="production",
        secret_key="a-production-secret-with-more-than-32-characters",
        encryption_key=Fernet.generate_key().decode(),
        database_url="postgresql+asyncpg://rag_app:secret@postgres/rag",
        auto_create_schema=False,
        frontend_url="https://rag.example.com",
        cors_origins=["https://rag.example.com"],
    )

    validate_runtime_settings(settings)
