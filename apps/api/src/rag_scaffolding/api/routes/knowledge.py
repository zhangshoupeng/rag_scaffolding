from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from rag_scaffolding.api.dependencies import EditorDep, PrincipalDep, SessionDep, SettingsDep
from rag_scaffolding.models.entities import Document, EmbeddingProfile, KnowledgeBase
from rag_scaffolding.schemas.api import KnowledgeBaseCreate, KnowledgeBaseResponse
from rag_scaffolding.services.access import accessible_knowledge_base_ids, can_access_knowledge_base
from rag_scaffolding.services.audit import record_audit
from rag_scaffolding.services.cleanup import cleanup_deleted_document
from rag_scaffolding.services.outbox import enqueue_task
from rag_scaffolding.services.quotas import enforce_resource_quotas
from rag_scaffolding.services.text import resolve_chunking_strategy

router = APIRouter(prefix="/knowledge-bases", tags=["knowledge-bases"])


@router.get("", response_model=list[KnowledgeBaseResponse])
async def list_knowledge_bases(session: SessionDep, principal: PrincipalDep) -> list[KnowledgeBase]:
    query = select(KnowledgeBase).where(
        KnowledgeBase.tenant_id == principal.tenant_id,
        KnowledgeBase.status == "active",
    )
    allowed = await accessible_knowledge_base_ids(session, principal)
    if allowed is not None:
        if not allowed:
            return []
        query = query.where(KnowledgeBase.id.in_(allowed))
    return list((await session.scalars(query.order_by(KnowledgeBase.created_at.desc()))).all())


@router.post("", response_model=KnowledgeBaseResponse, status_code=status.HTTP_201_CREATED)
async def create_knowledge_base(
    payload: KnowledgeBaseCreate,
    session: SessionDep,
    settings: SettingsDep,
    principal: EditorDep,
) -> KnowledgeBase:
    try:
        resolve_chunking_strategy(payload.chunk_strategy)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.embedding_profile_id:
        profile = await session.scalar(
            select(EmbeddingProfile).where(
                EmbeddingProfile.id == payload.embedding_profile_id,
                EmbeddingProfile.tenant_id == principal.tenant_id,
            )
        )
        if not profile:
            raise HTTPException(status_code=400, detail="Embedding profile not found")
    await enforce_resource_quotas(
        session,
        tenant_id=principal.tenant_id,
        settings=settings,
        increments={"knowledge_bases": 1},
    )
    item = KnowledgeBase(tenant_id=principal.tenant_id, **payload.model_dump())
    session.add(item)
    await session.flush()
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="knowledge_base.create",
        resource_type="knowledge_base",
        resource_id=item.id,
    )
    await session.commit()
    await session.refresh(item)
    return item


@router.get("/{knowledge_base_id}", response_model=KnowledgeBaseResponse)
async def get_knowledge_base(
    knowledge_base_id: str, session: SessionDep, principal: PrincipalDep
) -> KnowledgeBase:
    item = await session.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == knowledge_base_id,
            KnowledgeBase.tenant_id == principal.tenant_id,
        )
    )
    if not item or not await can_access_knowledge_base(session, principal, knowledge_base_id):
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return item


@router.delete("/{knowledge_base_id}", status_code=204)
async def delete_knowledge_base(
    knowledge_base_id: str,
    session: SessionDep,
    settings: SettingsDep,
    principal: EditorDep,
) -> None:
    item = await session.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == knowledge_base_id,
            KnowledgeBase.tenant_id == principal.tenant_id,
        )
    )
    if not item:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    deleted_at = datetime.now(UTC)
    item.status = "deleted"
    documents = list(
        (
            await session.scalars(
                select(Document).where(
                    Document.knowledge_base_id == item.id,
                    Document.tenant_id == principal.tenant_id,
                    Document.deleted_at.is_(None),
                )
            )
        ).all()
    )
    for document in documents:
        document.deleted_at = deleted_at
        document.active_version_id = None
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="knowledge_base.delete",
        resource_type="knowledge_base",
        resource_id=item.id,
        details={"documents": len(documents)},
    )
    if not settings.eager_tasks:
        for document in documents:
            enqueue_task(
                session,
                tenant_id=principal.tenant_id,
                task_name="rag.cleanup_document",
                args=[document.id, principal.tenant_id],
            )
    await session.commit()
    if settings.eager_tasks:
        for document in documents:
            await cleanup_deleted_document(document.id, principal.tenant_id)
