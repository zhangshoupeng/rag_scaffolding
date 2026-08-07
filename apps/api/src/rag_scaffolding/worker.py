import asyncio

from celery import Celery

from rag_scaffolding.core.config import get_settings, validate_runtime_settings
from rag_scaffolding.core.plugins import load_plugin_modules
from rag_scaffolding.db.session import engine
from rag_scaffolding.services.cleanup import cleanup_deleted_document
from rag_scaffolding.services.ingestion import process_ingestion

settings = get_settings()
validate_runtime_settings(settings)
load_plugin_modules(settings.plugin_modules)
celery_app = Celery("rag_scaffolding", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_publish_retry=False,
    broker_connection_retry_on_startup=True,
    broker_transport_options={
        "socket_connect_timeout": 2,
        "socket_timeout": 2,
        "retry_on_timeout": False,
    },
)


async def _run_ingestion(job_id: str, tenant_id: str = "") -> None:
    try:
        if tenant_id:
            await process_ingestion(job_id, tenant_id)
        else:
            await process_ingestion(job_id)
    finally:
        # Celery invokes each task through asyncio.run(). Drain pooled asyncpg
        # connections before that task's event loop is closed.
        await engine.dispose()


@celery_app.task(
    name="rag.ingest_document",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
)  # type: ignore[untyped-decorator]
def ingest_document(_: object, job_id: str, tenant_id: str) -> None:
    asyncio.run(_run_ingestion(job_id, tenant_id))


async def _run_cleanup(document_id: str, tenant_id: str) -> None:
    try:
        await cleanup_deleted_document(document_id, tenant_id)
    finally:
        await engine.dispose()


@celery_app.task(
    name="rag.cleanup_document",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 5},
)  # type: ignore[untyped-decorator]
def cleanup_document(_: object, document_id: str, tenant_id: str) -> None:
    asyncio.run(_run_cleanup(document_id, tenant_id))
