from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from redis.asyncio import Redis
from sqlalchemy import select

from rag_scaffolding.db.session import SessionLocal, set_tenant_context
from rag_scaffolding.models.entities import (
    Chunk,
    Document,
    DocumentVersion,
    IngestionJob,
    JobStatus,
    KnowledgeBase,
    Membership,
    OutboxEvent,
    Tenant,
    TenantRole,
    User,
)
from rag_scaffolding.services.outbox import enqueue_task, publish_outbox_batch
from rag_scaffolding.services.storage import get_object_store

pytestmark = pytest.mark.skipif(
    os.environ.get("RAG_RUN_FULL_STACK") != "1",
    reason="requires the dedicated PostgreSQL/Redis/MinIO/Celery stack",
)

COMPOSE_FILE = Path(__file__).with_name("docker-compose.yml")


async def _compose(*args: str) -> None:
    def run() -> None:
        subprocess.run(
            ["docker", "compose", "-f", str(COMPOSE_FILE), *args],
            check=True,
            capture_output=True,
            text=True,
        )

    await asyncio.to_thread(run)


async def _wait_for_redis() -> None:
    client = Redis.from_url(os.environ["RAG_REDIS_URL"])
    try:
        async with asyncio.timeout(20):
            while True:
                try:
                    if await client.ping():
                        return
                except Exception:
                    pass
                await asyncio.sleep(0.2)
    finally:
        await client.aclose()


async def _wait_for_object(key: str) -> None:
    async with asyncio.timeout(20):
        while True:
            try:
                await asyncio.to_thread(get_object_store().get, key)
                return
            except Exception:
                await asyncio.sleep(0.2)


async def _wait_for_job(
    job_id: str,
    tenant_id: str,
    statuses: set[JobStatus],
) -> IngestionJob:
    async with asyncio.timeout(45):
        while True:
            async with SessionLocal() as session:
                await set_tenant_context(session, tenant_id)
                job = await session.get(IngestionJob, job_id)
                assert job is not None
                if job.status in statuses:
                    return job
            await asyncio.sleep(0.2)


async def _new_job(
    *,
    tenant_id: str,
    knowledge_base_id: str,
    name: str,
    content: bytes,
) -> tuple[str, str, str, str]:
    digest = hashlib.sha256(content).hexdigest()
    async with SessionLocal() as session:
        await set_tenant_context(session, tenant_id)
        document = Document(
            tenant_id=tenant_id,
            knowledge_base_id=knowledge_base_id,
            name=name,
            source_type="upload",
        )
        session.add(document)
        await session.flush()
        object_key = f"{tenant_id}/{knowledge_base_id}/{document.id}/{digest}/{name}"
        version = DocumentVersion(
            tenant_id=tenant_id,
            document_id=document.id,
            version=1,
            sha256=digest,
            object_key=object_key,
            size_bytes=len(content),
            parsed_metadata={"content_type": "text/markdown", "size_bytes": len(content)},
        )
        session.add(version)
        await session.flush()
        job = IngestionJob(
            tenant_id=tenant_id,
            document_version_id=version.id,
            idempotency_key=f"full-stack:{document.id}",
        )
        session.add(job)
        await session.flush()
        event = enqueue_task(
            session,
            tenant_id=tenant_id,
            task_name="rag.ingest_document",
            args=[job.id, tenant_id],
        )
        await session.commit()
        return document.id, version.id, job.id, event.id


async def test_outbox_and_worker_recover_from_redis_and_minio_outages() -> None:
    suffix = uuid.uuid4().hex[:10]
    async with SessionLocal() as session:
        tenant = Tenant(name="Full stack tenant", slug=f"full-stack-{suffix}")
        user = User(
            email=f"full-stack-{suffix}@example.com",
            display_name="Full stack owner",
            password_hash=None,
        )
        session.add_all([tenant, user])
        await session.flush()
        session.add(
            Membership(tenant_id=tenant.id, user_id=user.id, role=TenantRole.owner)
        )
        await set_tenant_context(session, tenant.id)
        knowledge_base = KnowledgeBase(tenant_id=tenant.id, name="Integration knowledge")
        session.add(knowledge_base)
        await session.commit()
        tenant_id = tenant.id
        knowledge_base_id = knowledge_base.id

    first_content = b"# Recovery\n\nThe outbox preserves ingestion while Redis is unavailable."
    first_document_id, first_version_id, first_job_id, first_event_id = await _new_job(
        tenant_id=tenant_id,
        knowledge_base_id=knowledge_base_id,
        name="redis-recovery.md",
        content=first_content,
    )
    first_key = (
        f"{tenant_id}/{knowledge_base_id}/{first_document_id}/"
        f"{hashlib.sha256(first_content).hexdigest()}/redis-recovery.md"
    )
    await asyncio.to_thread(get_object_store().put, first_key, first_content, "text/markdown")

    await _compose("stop", "redis")
    failed_at = datetime.now(UTC)
    assert await publish_outbox_batch(now=failed_at) == (0, 1)
    async with SessionLocal() as session:
        event = await session.get(OutboxEvent, first_event_id)
        assert event is not None
        assert event.published_at is None
        assert event.attempts == 1
        assert event.last_error

    await _compose("start", "redis")
    await _wait_for_redis()
    assert await publish_outbox_batch(now=failed_at + timedelta(seconds=5)) == (1, 0)
    first_job = await _wait_for_job(first_job_id, tenant_id, {JobStatus.ready})
    assert first_job.attempts == 1

    async with SessionLocal() as session:
        await set_tenant_context(session, tenant_id)
        document = await session.get(Document, first_document_id)
        version = await session.get(DocumentVersion, first_version_id)
        chunks = list(
            (
                await session.scalars(
                    select(Chunk).where(Chunk.document_version_id == first_version_id)
                )
            ).all()
        )
        assert document is not None and document.active_version_id == first_version_id
        assert version is not None and version.raw_text == first_content.decode()
        assert chunks and "outbox preserves ingestion" in chunks[0].content

    second_content = b"# Object recovery\n\nCelery retries after MinIO becomes available again."
    second_document_id, _, second_job_id, _ = await _new_job(
        tenant_id=tenant_id,
        knowledge_base_id=knowledge_base_id,
        name="minio-recovery.md",
        content=second_content,
    )
    second_key = (
        f"{tenant_id}/{knowledge_base_id}/{second_document_id}/"
        f"{hashlib.sha256(second_content).hexdigest()}/minio-recovery.md"
    )
    await asyncio.to_thread(get_object_store().put, second_key, second_content, "text/markdown")
    await _compose("stop", "minio")
    assert await publish_outbox_batch() == (1, 0)
    failed_job = await _wait_for_job(second_job_id, tenant_id, {JobStatus.failed})
    assert failed_job.attempts >= 1

    await _compose("start", "minio")
    await _wait_for_object(second_key)
    recovered_job = await _wait_for_job(second_job_id, tenant_id, {JobStatus.ready})
    assert recovered_job.attempts >= 2
