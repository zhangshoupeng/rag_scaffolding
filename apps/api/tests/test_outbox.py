from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import delete

from rag_scaffolding.db.session import SessionLocal
from rag_scaffolding.models.entities import OutboxEvent, Tenant
from rag_scaffolding.services.outbox import enqueue_task, publish_outbox_batch


async def test_outbox_publishes_and_retries_without_losing_events(client: AsyncClient) -> None:
    del client
    async with SessionLocal() as session:
        await session.execute(delete(OutboxEvent))
        tenant = Tenant(name="Outbox Tenant", slug="outbox-tenant")
        session.add(tenant)
        await session.flush()
        successful = enqueue_task(
            session,
            tenant_id=tenant.id,
            task_name="rag.ingest_document",
            args=["job-1", tenant.id],
        )
        await session.commit()
        successful_id = successful.id

    calls: list[tuple[str, list[str], str]] = []

    def publish(task_name: str, args: list[str], task_id: str) -> None:
        calls.append((task_name, args, task_id))

    assert await publish_outbox_batch(publisher=publish) == (1, 0)
    assert calls == [("rag.ingest_document", ["job-1", tenant.id], successful_id)]

    async with SessionLocal() as session:
        published = await session.get(OutboxEvent, successful_id)
        assert published is not None
        assert published.published_at is not None
        assert published.attempts == 1
        published.published_at = datetime.now(UTC) - timedelta(days=8)

        failing = enqueue_task(
            session,
            tenant_id=tenant.id,
            task_name="rag.cleanup_document",
            args=["document-1", tenant.id],
        )
        await session.commit()
        failing_id = failing.id

    def fail(_: str, __: list[str], ___: str) -> None:
        raise ConnectionError("broker unavailable")

    now = datetime.now(UTC)
    assert await publish_outbox_batch(publisher=fail, now=now) == (0, 1)
    async with SessionLocal() as session:
        pending = await session.get(OutboxEvent, failing_id)
        assert await session.get(OutboxEvent, successful_id) is None
        assert pending is not None
        assert pending.published_at is None
        assert pending.attempts == 1
        available_at = pending.available_at.replace(tzinfo=UTC)
        assert available_at > now
        assert pending.last_error == "broker unavailable"


async def test_outbox_event_rolls_back_with_business_transaction(client: AsyncClient) -> None:
    del client
    async with SessionLocal() as session:
        tenant = Tenant(name="Rollback Tenant", slug="outbox-rollback-tenant")
        session.add(tenant)
        await session.flush()
        event = enqueue_task(
            session,
            tenant_id=tenant.id,
            task_name="rag.cleanup_document",
            args=["rolled-back-document", tenant.id],
        )
        await session.flush()
        event_id = event.id
        await session.rollback()

    async with SessionLocal() as session:
        assert await session.get(OutboxEvent, event_id) is None
