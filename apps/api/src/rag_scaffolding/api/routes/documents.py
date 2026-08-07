import asyncio
import hashlib
import mimetypes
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
    JobResponse,
    UrlIngestRequest,
)
from rag_scaffolding.services.access import can_access_knowledge_base
from rag_scaffolding.services.audit import record_audit
from rag_scaffolding.services.ingestion import process_ingestion
from rag_scaffolding.services.storage import get_object_store
from rag_scaffolding.worker import ingest_document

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


async def _dispatch(job_id: str, tenant_id: str, settings: SettingsDep) -> None:
    if settings.eager_tasks:
        await process_ingestion(job_id, tenant_id)
    else:
        ingest_document.delay(job_id, tenant_id)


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
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="document.upload",
        resource_type="document",
        resource_id=document.id,
        details={"filename": name, "sha256": digest},
    )
    await session.commit()
    await _dispatch(job.id, principal.tenant_id, settings)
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
    await session.commit()
    await _dispatch(job.id, principal.tenant_id, settings)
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
    await session.commit()
    await _dispatch(job.id, principal.tenant_id, settings)
    await session.refresh(job)
    return job


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: str, session: SessionDep, principal: EditorDep) -> None:
    document = await session.scalar(
        select(Document).where(
            Document.id == document_id, Document.tenant_id == principal.tenant_id
        )
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    document.deleted_at = datetime.now(UTC)
    document.active_version_id = None
    await session.commit()
