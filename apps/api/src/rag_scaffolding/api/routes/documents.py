import asyncio
import hashlib
import mimetypes
import uuid
from contextlib import suppress
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import desc, func, select

from rag_scaffolding.api.dependencies import EditorDep, PrincipalDep, SessionDep, SettingsDep
from rag_scaffolding.models.entities import (
    Chunk,
    Document,
    DocumentVersion,
    IngestionJob,
    JobStatus,
    KnowledgeBase,
)
from rag_scaffolding.schemas.api import (
    ChunkPreviewResponse,
    DocumentChunksResponse,
    DocumentResponse,
    DocumentVersionResponse,
    JobResponse,
    UrlIngestRequest,
    UrlRefreshRequest,
)
from rag_scaffolding.services.access import can_access_knowledge_base
from rag_scaffolding.services.audit import record_audit
from rag_scaffolding.services.cleanup import cleanup_deleted_document
from rag_scaffolding.services.ingestion import next_document_version, process_ingestion
from rag_scaffolding.services.outbox import enqueue_task
from rag_scaffolding.services.quotas import enforce_resource_quotas
from rag_scaffolding.services.storage import get_object_store

router = APIRouter(tags=["documents"])


async def _knowledge_base(
    session: SessionDep, principal: PrincipalDep, knowledge_base_id: str
) -> KnowledgeBase:
    item = await session.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == knowledge_base_id,
            KnowledgeBase.tenant_id == principal.tenant_id,
            KnowledgeBase.status == "active",
        )
    )
    if not item or not await can_access_knowledge_base(session, principal, knowledge_base_id):
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return item


def _enqueue_ingestion(
    session: SessionDep, job_id: str, tenant_id: str, settings: SettingsDep
) -> None:
    if not settings.eager_tasks:
        enqueue_task(
            session,
            tenant_id=tenant_id,
            task_name="rag.ingest_document",
            args=[job_id, tenant_id],
        )


def _enqueue_cleanup(
    session: SessionDep, document_id: str, tenant_id: str, settings: SettingsDep
) -> None:
    if not settings.eager_tasks:
        enqueue_task(
            session,
            tenant_id=tenant_id,
            task_name="rag.cleanup_document",
            args=[document_id, tenant_id],
        )


async def _run_eager_ingestion(job_id: str, tenant_id: str, settings: SettingsDep) -> None:
    if settings.eager_tasks:
        await process_ingestion(job_id, tenant_id)


async def _run_eager_cleanup(document_id: str, tenant_id: str, settings: SettingsDep) -> None:
    if settings.eager_tasks:
        await cleanup_deleted_document(document_id, tenant_id)


async def _document(
    document_id: str,
    session: SessionDep,
    principal: PrincipalDep,
    *,
    for_update: bool = False,
) -> Document:
    query = select(Document).where(
        Document.id == document_id,
        Document.tenant_id == principal.tenant_id,
        Document.deleted_at.is_(None),
    )
    if for_update:
        query = query.with_for_update()
    document = await session.scalar(query)
    if not document or not await can_access_knowledge_base(
        session, principal, document.knowledge_base_id
    ):
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.get("/knowledge-bases/{knowledge_base_id}/documents", response_model=list[DocumentResponse])
async def list_documents(
    knowledge_base_id: str, session: SessionDep, principal: PrincipalDep
) -> list[Document]:
    await _knowledge_base(session, principal, knowledge_base_id)
    return list(
        (
            await session.scalars(
                select(Document)
                .where(
                    Document.tenant_id == principal.tenant_id,
                    Document.knowledge_base_id == knowledge_base_id,
                    Document.deleted_at.is_(None),
                )
                .order_by(Document.created_at.desc())
            )
        ).all()
    )


@router.get(
    "/documents/{document_id}/chunks",
    response_model=DocumentChunksResponse,
)
async def preview_document_chunks(
    document_id: str,
    session: SessionDep,
    principal: PrincipalDep,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> DocumentChunksResponse:
    document = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.tenant_id == principal.tenant_id,
            Document.deleted_at.is_(None),
        )
    )
    if not document or not await can_access_knowledge_base(
        session, principal, document.knowledge_base_id
    ):
        raise HTTPException(status_code=404, detail="Document not found")

    version_id = document.active_version_id
    version_status = "processing"
    if version_id:
        version = await session.get(DocumentVersion, version_id)
        if version:
            version_status = version.status.value
    else:
        latest_version = await session.scalar(
            select(DocumentVersion)
            .where(
                DocumentVersion.document_id == document.id,
                DocumentVersion.tenant_id == principal.tenant_id,
            )
            .order_by(desc(DocumentVersion.version))
        )
        if latest_version:
            version_status = latest_version.status.value

    if not version_id:
        return DocumentChunksResponse(
            document_id=document.id,
            document_name=document.name,
            version_id=None,
            status=version_status,
            items=[],
            total=0,
            limit=limit,
            offset=offset,
        )

    chunk_filter = [
        Chunk.tenant_id == principal.tenant_id,
        Chunk.document_version_id == version_id,
    ]
    total = int(await session.scalar(select(func.count(Chunk.id)).where(*chunk_filter)) or 0)
    chunks = list(
        (
            await session.scalars(
                select(Chunk)
                .where(*chunk_filter)
                .order_by(Chunk.ordinal)
                .offset(offset)
                .limit(limit)
            )
        ).all()
    )
    return DocumentChunksResponse(
        document_id=document.id,
        document_name=document.name,
        version_id=version_id,
        status=version_status,
        items=[ChunkPreviewResponse.model_validate(chunk) for chunk in chunks],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/documents/{document_id}/versions", response_model=list[DocumentVersionResponse])
async def list_document_versions(
    document_id: str,
    session: SessionDep,
    principal: PrincipalDep,
) -> list[DocumentVersion]:
    document = await _document(document_id, session, principal)
    return list(
        (
            await session.scalars(
                select(DocumentVersion)
                .where(
                    DocumentVersion.document_id == document.id,
                    DocumentVersion.tenant_id == principal.tenant_id,
                )
                .order_by(DocumentVersion.version.desc())
            )
        ).all()
    )


@router.post(
    "/knowledge-bases/{knowledge_base_id}/documents/upload",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    knowledge_base_id: str,
    session: SessionDep,
    settings: SettingsDep,
    principal: EditorDep,
    file: Annotated[UploadFile, File()],
    idempotency_key: Annotated[str | None, Form()] = None,
) -> IngestionJob:
    await _knowledge_base(session, principal, knowledge_base_id)
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.max_upload_mb} MB")
    if not data:
        raise HTTPException(status_code=400, detail="File is empty")
    digest = hashlib.sha256(data).hexdigest()
    idem = idempotency_key or f"upload:{knowledge_base_id}:{digest}"
    existing = await session.scalar(
        select(IngestionJob).where(
            IngestionJob.tenant_id == principal.tenant_id,
            IngestionJob.idempotency_key == idem,
        )
    )
    if existing:
        return existing
    await enforce_resource_quotas(
        session,
        tenant_id=principal.tenant_id,
        settings=settings,
        increments={"documents": 1, "storage_bytes": len(data)},
    )
    name = file.filename or "document"
    document = Document(
        tenant_id=principal.tenant_id,
        knowledge_base_id=knowledge_base_id,
        name=name,
        source_type="upload",
    )
    session.add(document)
    await session.flush()
    object_key = f"{principal.tenant_id}/{knowledge_base_id}/{document.id}/{digest}/{name}"
    content_type = file.content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
    try:
        await asyncio.to_thread(get_object_store().put, object_key, data, content_type)
    except Exception as exc:
        await session.rollback()
        raise HTTPException(status_code=503, detail="Object storage is unavailable") from exc
    version = DocumentVersion(
        tenant_id=principal.tenant_id,
        document_id=document.id,
        version=1,
        sha256=digest,
        object_key=object_key,
        size_bytes=len(data),
        parsed_metadata={"content_type": content_type, "size_bytes": len(data)},
    )
    session.add(version)
    await session.flush()
    job = IngestionJob(
        tenant_id=principal.tenant_id,
        document_version_id=version.id,
        idempotency_key=idem,
    )
    session.add(job)
    await session.flush()
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="document.upload",
        resource_type="document",
        resource_id=document.id,
        details={"filename": name, "sha256": digest},
    )
    _enqueue_ingestion(session, job.id, principal.tenant_id, settings)
    await session.commit()
    await _run_eager_ingestion(job.id, principal.tenant_id, settings)
    await session.refresh(job)
    return job


@router.post(
    "/documents/{document_id}/versions/upload",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document_version(
    document_id: str,
    session: SessionDep,
    settings: SettingsDep,
    principal: EditorDep,
    file: Annotated[UploadFile, File()],
    idempotency_key: Annotated[str | None, Form()] = None,
) -> IngestionJob:
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.max_upload_mb} MB")
    if not data:
        raise HTTPException(status_code=400, detail="File is empty")

    document = await _document(document_id, session, principal, for_update=True)
    if document.source_type != "upload":
        raise HTTPException(status_code=409, detail="Only uploaded documents accept file versions")
    digest = hashlib.sha256(data).hexdigest()
    idem = idempotency_key or f"upload-version:{document.id}:{digest}"
    existing_job = await session.scalar(
        select(IngestionJob).where(
            IngestionJob.tenant_id == principal.tenant_id,
            IngestionJob.idempotency_key == idem,
        )
    )
    if existing_job:
        return existing_job
    existing_version = await session.scalar(
        select(DocumentVersion).where(
            DocumentVersion.document_id == document.id,
            DocumentVersion.sha256 == digest,
        )
    )
    if existing_version:
        duplicate_job: IngestionJob | None = await session.scalar(
            select(IngestionJob)
            .where(IngestionJob.document_version_id == existing_version.id)
            .order_by(IngestionJob.created_at.desc())
        )
        if duplicate_job:
            return duplicate_job
        raise HTTPException(status_code=409, detail="This document content already exists")

    await enforce_resource_quotas(
        session,
        tenant_id=principal.tenant_id,
        settings=settings,
        increments={"storage_bytes": len(data)},
    )

    version_number = await next_document_version(session, document.id)
    filename = file.filename or document.name
    content_type = (
        file.content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    )
    object_key = (
        f"{principal.tenant_id}/{document.knowledge_base_id}/{document.id}/{digest}/{filename}"
    )
    try:
        await asyncio.to_thread(get_object_store().put, object_key, data, content_type)
        version = DocumentVersion(
            tenant_id=principal.tenant_id,
            document_id=document.id,
            version=version_number,
            sha256=digest,
            object_key=object_key,
            size_bytes=len(data),
            parsed_metadata={
                "content_type": content_type,
                "size_bytes": len(data),
                "filename": filename,
            },
        )
        session.add(version)
        await session.flush()
        job = IngestionJob(
            tenant_id=principal.tenant_id,
            document_version_id=version.id,
            idempotency_key=idem,
        )
        session.add(job)
        await session.flush()
        record_audit(
            session,
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="document.version.upload",
            resource_type="document",
            resource_id=document.id,
            details={"version": version_number, "filename": filename, "sha256": digest},
        )
        _enqueue_ingestion(session, job.id, principal.tenant_id, settings)
        await session.commit()
    except Exception:
        await session.rollback()
        with suppress(Exception):
            await asyncio.to_thread(get_object_store().delete, object_key)
        raise
    await _run_eager_ingestion(job.id, principal.tenant_id, settings)
    await session.refresh(job)
    return job


@router.post(
    "/knowledge-bases/{knowledge_base_id}/documents/url",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def ingest_url(
    knowledge_base_id: str,
    payload: UrlIngestRequest,
    session: SessionDep,
    settings: SettingsDep,
    principal: EditorDep,
) -> IngestionJob:
    await _knowledge_base(session, principal, knowledge_base_id)
    url = str(payload.url)
    idem = f"url:{knowledge_base_id}:{hashlib.sha256(url.encode()).hexdigest()}"
    existing = await session.scalar(
        select(IngestionJob).where(
            IngestionJob.tenant_id == principal.tenant_id,
            IngestionJob.idempotency_key == idem,
        )
    )
    if existing:
        return existing
    await enforce_resource_quotas(
        session,
        tenant_id=principal.tenant_id,
        settings=settings,
        increments={"documents": 1},
    )
    document = Document(
        tenant_id=principal.tenant_id,
        knowledge_base_id=knowledge_base_id,
        name=url,
        source_type="url",
        source_uri=url,
    )
    session.add(document)
    await session.flush()
    version = DocumentVersion(
        tenant_id=principal.tenant_id,
        document_id=document.id,
        version=1,
        sha256=hashlib.sha256(url.encode()).hexdigest(),
        parsed_metadata={"max_pages": payload.max_pages, "max_depth": payload.max_depth},
    )
    session.add(version)
    await session.flush()
    job = IngestionJob(
        tenant_id=principal.tenant_id,
        document_version_id=version.id,
        idempotency_key=idem,
    )
    session.add(job)
    await session.flush()
    _enqueue_ingestion(session, job.id, principal.tenant_id, settings)
    await session.commit()
    await _run_eager_ingestion(job.id, principal.tenant_id, settings)
    await session.refresh(job)
    return job


@router.post(
    "/documents/{document_id}/refresh",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def refresh_url_document(
    document_id: str,
    payload: UrlRefreshRequest,
    session: SessionDep,
    settings: SettingsDep,
    principal: EditorDep,
) -> IngestionJob:
    document = await _document(document_id, session, principal, for_update=True)
    if document.source_type != "url" or not document.source_uri:
        raise HTTPException(status_code=409, detail="Only URL documents can be refreshed")
    version_number = await next_document_version(session, document.id)
    placeholder_sha = hashlib.sha256(f"{document.source_uri}:{uuid.uuid4()}".encode()).hexdigest()
    version = DocumentVersion(
        tenant_id=principal.tenant_id,
        document_id=document.id,
        version=version_number,
        sha256=placeholder_sha,
        parsed_metadata={"max_pages": payload.max_pages, "max_depth": payload.max_depth},
    )
    session.add(version)
    await session.flush()
    job = IngestionJob(
        tenant_id=principal.tenant_id,
        document_version_id=version.id,
        idempotency_key=f"url-refresh:{document.id}:{version.id}",
    )
    session.add(job)
    await session.flush()
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="document.url.refresh",
        resource_type="document",
        resource_id=document.id,
        details={"version": version_number, "url": document.source_uri},
    )
    _enqueue_ingestion(session, job.id, principal.tenant_id, settings)
    await session.commit()
    await _run_eager_ingestion(job.id, principal.tenant_id, settings)
    await session.refresh(job)
    return job


@router.get("/jobs", response_model=list[JobResponse])
async def list_jobs(session: SessionDep, principal: PrincipalDep) -> list[IngestionJob]:
    return list(
        (
            await session.scalars(
                select(IngestionJob)
                .where(IngestionJob.tenant_id == principal.tenant_id)
                .order_by(IngestionJob.created_at.desc())
                .limit(100)
            )
        ).all()
    )


@router.post("/jobs/{job_id}/retry", response_model=JobResponse)
async def retry_job(
    job_id: str, session: SessionDep, settings: SettingsDep, principal: EditorDep
) -> IngestionJob:
    job = await session.scalar(
        select(IngestionJob).where(
            IngestionJob.id == job_id, IngestionJob.tenant_id == principal.tenant_id
        )
    )
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status not in {JobStatus.failed, JobStatus.cancelled}:
        raise HTTPException(status_code=409, detail="Only failed or cancelled jobs can be retried")
    job.status = JobStatus.queued
    job.stage = "queued"
    job.error_code = None
    job.error_message = None
    _enqueue_ingestion(session, job.id, principal.tenant_id, settings)
    await session.commit()
    await _run_eager_ingestion(job.id, principal.tenant_id, settings)
    await session.refresh(job)
    return job


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(
    document_id: str,
    session: SessionDep,
    settings: SettingsDep,
    principal: EditorDep,
) -> None:
    document = await session.scalar(
        select(Document).where(
            Document.id == document_id, Document.tenant_id == principal.tenant_id
        )
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    document.deleted_at = datetime.now(UTC)
    document.active_version_id = None
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="document.delete",
        resource_type="document",
        resource_id=document.id,
    )
    _enqueue_cleanup(session, document.id, principal.tenant_id, settings)
    await session.commit()
    await _run_eager_cleanup(document.id, principal.tenant_id, settings)
