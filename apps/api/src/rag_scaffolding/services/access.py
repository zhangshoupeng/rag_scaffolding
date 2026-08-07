from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.api.dependencies import Principal
from rag_scaffolding.models.entities import KnowledgeBase, KnowledgeBaseGrant, RagApp, TenantRole

PRIVILEGED_ROLES = {TenantRole.owner, TenantRole.admin, TenantRole.editor}


async def accessible_knowledge_base_ids(
    session: AsyncSession, principal: Principal
) -> set[str] | None:
    """Return None for tenant-wide access, otherwise the explicitly granted KB ids."""
    if principal.role in PRIVILEGED_ROLES:
        return None
    return set(
        (
            await session.scalars(
                select(KnowledgeBaseGrant.knowledge_base_id)
                .join(KnowledgeBase, KnowledgeBase.id == KnowledgeBaseGrant.knowledge_base_id)
                .where(
                    KnowledgeBaseGrant.tenant_id == principal.tenant_id,
                    KnowledgeBaseGrant.user_id == principal.user_id,
                    KnowledgeBaseGrant.permission == "read",
                    KnowledgeBase.tenant_id == principal.tenant_id,
                    KnowledgeBase.status == "active",
                )
            )
        ).all()
    )


async def can_access_knowledge_base(
    session: AsyncSession, principal: Principal, knowledge_base_id: str
) -> bool:
    item = await session.scalar(
        select(KnowledgeBase.id).where(
            KnowledgeBase.id == knowledge_base_id,
            KnowledgeBase.tenant_id == principal.tenant_id,
            KnowledgeBase.status == "active",
        )
    )
    if not item:
        return False
    allowed = await accessible_knowledge_base_ids(session, principal)
    return allowed is None or knowledge_base_id in allowed


async def can_access_app(session: AsyncSession, principal: Principal, app: RagApp) -> bool:
    if app.tenant_id != principal.tenant_id:
        return False
    active_ids = set(
        (
            await session.scalars(
                select(KnowledgeBase.id).where(
                    KnowledgeBase.id.in_(app.knowledge_base_ids),
                    KnowledgeBase.tenant_id == principal.tenant_id,
                    KnowledgeBase.status == "active",
                )
            )
        ).all()
    )
    if active_ids != set(app.knowledge_base_ids):
        return False
    allowed = await accessible_knowledge_base_ids(session, principal)
    return allowed is None or set(app.knowledge_base_ids).issubset(allowed)
