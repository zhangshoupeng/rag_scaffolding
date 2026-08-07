#!/usr/bin/env bash
set -euo pipefail

integration_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
compose_file="$integration_root/apps/api/integration/docker-compose.yml"

cleanup() {
  docker compose -f "$compose_file" down --volumes --remove-orphans
}
trap cleanup EXIT

cd "$integration_root"
docker compose -f "$compose_file" up -d --wait postgres redis minio

uv sync --package rag-scaffolding-api --extra dev --locked
RAG_ENV=test \
RAG_DATABASE_URL=postgresql+asyncpg://rag:rag@localhost:55433/rag \
RAG_AUTO_CREATE_SCHEMA=false \
  uv run --directory apps/api alembic upgrade head

export RAG_RUN_FULL_STACK=1
export RAG_ENV=test
export RAG_AUTO_CREATE_SCHEMA=false
export RAG_DATABASE_URL=postgresql+asyncpg://rag_app:integration-password@localhost:55433/rag
export RAG_MIGRATION_DATABASE_URL=postgresql+asyncpg://rag:rag@localhost:55433/rag
export RAG_REDIS_URL=redis://localhost:56380/0
export RAG_S3_ENDPOINT=http://localhost:59000
export RAG_S3_ACCESS_KEY=rag
export RAG_S3_SECRET_KEY=rag-scaffolding
export RAG_S3_BUCKET=rag-integration
export RAG_S3_CONNECT_TIMEOUT_SECONDS=1
export RAG_S3_READ_TIMEOUT_SECONDS=1
export RAG_S3_MAX_ATTEMPTS=1
export RAG_SECRET_KEY=integration-secret-key-with-at-least-32-characters

uv run --directory apps/api python integration/bootstrap_postgres.py
docker compose -f "$compose_file" up -d --build worker
uv run --directory apps/api pytest integration/test_full_stack.py -q
