import os
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

database_file = Path(tempfile.gettempdir()) / "rag_scaffolding_pytest.db"
database_file.unlink(missing_ok=True)
os.environ["RAG_ENV"] = "test"
os.environ["RAG_DATABASE_URL"] = f"sqlite+aiosqlite:///{database_file}"
os.environ["RAG_AUTO_CREATE_SCHEMA"] = "true"
os.environ["RAG_SECRET_KEY"] = "pytest-secret-key-with-at-least-32-characters"

from rag_scaffolding.main import app  # noqa: E402


@pytest.fixture(scope="session")
async def client() -> AsyncIterator[AsyncClient]:
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as test_client:
            yield test_client


def pytest_sessionfinish() -> None:
    database_file.unlink(missing_ok=True)
