FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS source

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy

WORKDIR /app
RUN useradd --create-home --uid 10001 rag
COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/pyproject.toml
COPY apps/api/src apps/api/src
COPY apps/api/alembic.ini apps/api/alembic.ini
COPY apps/api/alembic apps/api/alembic

FROM source AS api
RUN uv sync --frozen --package rag-scaffolding-api --no-dev
USER rag
WORKDIR /app/apps/api
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "rag_scaffolding.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM source AS worker
RUN uv sync --frozen --package rag-scaffolding-api --extra ingestion --no-dev
USER rag
WORKDIR /app/apps/api
ENV PATH="/app/.venv/bin:$PATH"
CMD ["celery", "-A", "rag_scaffolding.worker:celery_app", "worker", "--loglevel=INFO"]

# The full-stack CI path exercises built-in Markdown ingestion without the
# heavyweight Docling models used by the production worker image.
FROM source AS integration-worker
RUN uv sync --frozen --package rag-scaffolding-api --no-dev
USER rag
WORKDIR /app/apps/api
ENV PATH="/app/.venv/bin:$PATH"
CMD ["celery", "-A", "rag_scaffolding.worker:celery_app", "worker", "--loglevel=INFO", "--concurrency=1"]
