from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.core.config import get_settings, validate_runtime_settings
from rag_scaffolding.db.session import SessionLocal, engine
from rag_scaffolding.models.entities import OutboxEvent

logger = logging.getLogger(__name__)

TaskPublisher = Callable[[str, list[str], str], None]
TASK_ARITY = {
    "rag.ingest_document": 2,
    "rag.cleanup_document": 2,
}


def enqueue_task(
    session: AsyncSession,
    *,
    tenant_id: str,
    task_name: str,
    args: list[str],
) -> OutboxEvent:
    event = OutboxEvent(
        tenant_id=tenant_id,
        task_name=task_name,
        payload={"args": args},
    )
    session.add(event)
    return event


def _celery_publish(task_name: str, args: list[str], task_id: str) -> None:
    from rag_scaffolding.worker import celery_app

    celery_app.send_task(task_name, args=args, task_id=task_id)


def _event_args(event: OutboxEvent) -> list[str]:
    expected_arity = TASK_ARITY.get(event.task_name)
    if expected_arity is None:
        raise ValueError(f"Unsupported outbox task: {event.task_name}")
    raw_args = event.payload.get("args", [])
    if not isinstance(raw_args, list) or not all(isinstance(item, str) for item in raw_args):
        raise ValueError("Outbox payload args must be a list of strings")
    if len(raw_args) != expected_arity:
        raise ValueError(f"Outbox task {event.task_name} requires {expected_arity} args")
    return raw_args


async def publish_outbox_batch(
    *,
    batch_size: int = 100,
    retention_days: int = 7,
    publisher: TaskPublisher | None = None,
    now: datetime | None = None,
) -> tuple[int, int]:
    active_publisher = publisher or _celery_publish
    current_time = now or datetime.now(UTC)
    published = 0
    failed = 0
    async with SessionLocal() as session:
        await session.execute(
            delete(OutboxEvent).where(
                OutboxEvent.published_at.is_not(None),
                OutboxEvent.published_at < current_time - timedelta(days=retention_days),
            )
        )
        query = (
            select(OutboxEvent)
            .where(
                OutboxEvent.published_at.is_(None),
                OutboxEvent.available_at <= current_time,
            )
            .order_by(OutboxEvent.created_at, OutboxEvent.id)
            .limit(batch_size)
        )
        if session.bind and session.bind.dialect.name == "postgresql":
            query = query.with_for_update(skip_locked=True)
        events = list((await session.scalars(query)).all())
        for event in events:
            try:
                active_publisher(event.task_name, _event_args(event), event.id)
            except Exception as exc:
                event.attempts += 1
                delay_seconds = min(300, 2 ** min(event.attempts, 8))
                event.available_at = current_time + timedelta(seconds=delay_seconds)
                event.last_error = str(exc)[:2000]
                failed += 1
                logger.warning(
                    "outbox_publish_failed",
                    extra={"event_id": event.id, "task_name": event.task_name},
                    exc_info=True,
                )
            else:
                event.attempts += 1
                event.published_at = current_time
                event.last_error = None
                published += 1
        await session.commit()
    return published, failed


async def run_outbox_publisher() -> None:
    settings = get_settings()
    validate_runtime_settings(settings)
    try:
        while True:
            published, failed = await publish_outbox_batch(
                batch_size=settings.outbox_batch_size,
                retention_days=settings.outbox_retention_days,
            )
            if published or failed:
                logger.info(
                    "outbox_batch_processed", extra={"published": published, "failed": failed}
                )
            if published < settings.outbox_batch_size:
                await asyncio.sleep(settings.outbox_poll_seconds)
    finally:
        await engine.dispose()


def main() -> None:
    try:
        asyncio.run(run_outbox_publisher())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
