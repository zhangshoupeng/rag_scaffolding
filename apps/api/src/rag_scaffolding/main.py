from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware

from rag_scaffolding.api.router import api_router
from rag_scaffolding.api.routes.chat import openai_chat_completion
from rag_scaffolding.core.config import get_settings, validate_runtime_settings
from rag_scaffolding.core.observability import configure_observability
from rag_scaffolding.core.plugins import load_plugin_modules
from rag_scaffolding.db.base import Base
from rag_scaffolding.db.session import engine

settings = get_settings()
validate_runtime_settings(settings)
load_plugin_modules(settings.plugin_modules)
configure_observability(settings)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if settings.auto_create_schema:
        async with engine.begin() as connection:
            if connection.dialect.name == "postgresql":
                await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await connection.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    openapi_url=f"{settings.api_prefix}/openapi.json",
    docs_url=f"{settings.api_prefix}/docs",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, same_site="lax")
app.include_router(api_router, prefix=settings.api_prefix)
app.post("/v1/chat/completions", tags=["openai-compatible"])(openai_chat_completion)


@app.get("/health/live", tags=["health"])
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
async def readiness() -> dict[str, str]:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    return {"status": "ready"}


FastAPIInstrumentor.instrument_app(app)
