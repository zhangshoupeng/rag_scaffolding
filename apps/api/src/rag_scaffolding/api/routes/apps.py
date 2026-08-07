from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from rag_scaffolding.api.dependencies import EditorDep, PrincipalDep, SessionDep, SettingsDep
from rag_scaffolding.models.entities import KnowledgeBase, RagApp
from rag_scaffolding.schemas.api import PublishRequest, RagAppCreate, RagAppResponse
from rag_scaffolding.services.access import accessible_knowledge_base_ids
from rag_scaffolding.services.audit import record_audit
from rag_scaffolding.services.quotas import enforce_resource_quotas

router = APIRouter(prefix="/rag-apps", tags=["rag-apps"])


async def _validate_knowledge_bases(
    session: SessionDep, tenant_id: str, knowledge_base_ids: list[str]
) -> None:
    items = (
        await session.scalars(
            select(KnowledgeBase).where(
                KnowledgeBase.tenant_id == tenant_id,
                KnowledgeBase.id.in_(knowledge_base_ids),
                KnowledgeBase.status == "active",
            )
        )
    ).all()
    if len(items) != len(set(knowledge_base_ids)):
        raise HTTPException(status_code=400, detail="One or more knowledge bases are invalid")
    profiles = {item.embedding_profile_id for item in items}
    if len(profiles) > 1:
        raise HTTPException(
            status_code=400, detail="RAG app knowledge bases must share an embedding profile"
        )


@router.get("", response_model=list[RagAppResponse])
async def list_apps(session: SessionDep, principal: PrincipalDep) -> list[RagApp]:
    apps = list(
        (
            await session.scalars(
                select(RagApp)
                .where(RagApp.tenant_id == principal.tenant_id)
                .order_by(RagApp.created_at.desc())
            )
        ).all()
    )
    allowed = await accessible_knowledge_base_ids(session, principal)
    if allowed is None:
        return apps
    return [item for item in apps if set(item.knowledge_base_ids).issubset(allowed)]


@router.post("", response_model=RagAppResponse, status_code=status.HTTP_201_CREATED)
async def create_app(
    payload: RagAppCreate,
    session: SessionDep,
    settings: SettingsDep,
    principal: EditorDep,
) -> RagApp:
    await _validate_knowledge_bases(session, principal.tenant_id, payload.knowledge_base_ids)
    await enforce_resource_quotas(
        session,
        tenant_id=principal.tenant_id,
        settings=settings,
        increments={"rag_apps": 1},
    )
    item = RagApp(tenant_id=principal.tenant_id, **payload.model_dump())
    session.add(item)
    await session.flush()
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="rag_app.create",
        resource_type="rag_app",
        resource_id=item.id,
    )
    await session.commit()
    await session.refresh(item)
    return item


@router.post("/{app_id}/publish", response_model=RagAppResponse)
async def publish_app(
    app_id: str, payload: PublishRequest, session: SessionDep, principal: EditorDep
) -> RagApp:
    item = await session.scalar(
        select(RagApp).where(RagApp.id == app_id, RagApp.tenant_id == principal.tenant_id)
    )
    if not item:
        raise HTTPException(status_code=404, detail="RAG app not found")
    item.published = payload.published
    item.version += 1
    await session.commit()
    await session.refresh(item)
    return item
