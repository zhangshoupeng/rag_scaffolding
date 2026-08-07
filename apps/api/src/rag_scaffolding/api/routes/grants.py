from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from rag_scaffolding.api.dependencies import AdminDep, SessionDep
from rag_scaffolding.models.entities import (
    KnowledgeBase,
    KnowledgeBaseGrant,
    Membership,
    User,
)
from rag_scaffolding.schemas.api import (
    KnowledgeBaseGrantCreate,
    KnowledgeBaseGrantResponse,
)
from rag_scaffolding.services.audit import record_audit

router = APIRouter(prefix="/knowledge-bases", tags=["knowledge-base-grants"])


def _response(grant: KnowledgeBaseGrant, user: User) -> KnowledgeBaseGrantResponse:
    return KnowledgeBaseGrantResponse(
        id=grant.id,
        knowledge_base_id=grant.knowledge_base_id,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        permission=grant.permission,
        created_at=grant.created_at,
    )


async def _knowledge_base(session: SessionDep, tenant_id: str, knowledge_base_id: str) -> None:
    found = await session.scalar(
        select(KnowledgeBase.id).where(
            KnowledgeBase.id == knowledge_base_id,
            KnowledgeBase.tenant_id == tenant_id,
            KnowledgeBase.status == "active",
        )
    )
    if not found:
        raise HTTPException(status_code=404, detail="Knowledge base not found")


@router.get("/{knowledge_base_id}/grants", response_model=list[KnowledgeBaseGrantResponse])
async def list_grants(
    knowledge_base_id: str, session: SessionDep, principal: AdminDep
) -> list[KnowledgeBaseGrantResponse]:
    await _knowledge_base(session, principal.tenant_id, knowledge_base_id)
    rows = (
        await session.execute(
            select(KnowledgeBaseGrant, User)
            .join(User, User.id == KnowledgeBaseGrant.user_id)
            .where(
                KnowledgeBaseGrant.tenant_id == principal.tenant_id,
                KnowledgeBaseGrant.knowledge_base_id == knowledge_base_id,
            )
            .order_by(User.display_name)
        )
    ).all()
    return [_response(grant, user) for grant, user in rows]


@router.post(
    "/{knowledge_base_id}/grants",
    response_model=KnowledgeBaseGrantResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_grant(
    knowledge_base_id: str,
    payload: KnowledgeBaseGrantCreate,
    session: SessionDep,
    principal: AdminDep,
) -> KnowledgeBaseGrantResponse:
    await _knowledge_base(session, principal.tenant_id, knowledge_base_id)
    membership = await session.scalar(
        select(Membership).where(
            Membership.tenant_id == principal.tenant_id,
            Membership.user_id == payload.user_id,
        )
    )
    if not membership:
        raise HTTPException(status_code=400, detail="User is not a tenant member")
    if await session.scalar(
        select(KnowledgeBaseGrant.id).where(
            KnowledgeBaseGrant.tenant_id == principal.tenant_id,
            KnowledgeBaseGrant.knowledge_base_id == knowledge_base_id,
            KnowledgeBaseGrant.user_id == payload.user_id,
        )
    ):
        raise HTTPException(status_code=409, detail="Access is already granted")
    user = await session.get(User, payload.user_id)
    assert user is not None
    grant = KnowledgeBaseGrant(
        tenant_id=principal.tenant_id,
        knowledge_base_id=knowledge_base_id,
        user_id=payload.user_id,
        permission=payload.permission,
    )
    session.add(grant)
    await session.flush()
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="knowledge_base.grant",
        resource_type="knowledge_base_grant",
        resource_id=grant.id,
        details={"knowledge_base_id": knowledge_base_id, "user_id": payload.user_id},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Access is already granted") from exc
    return _response(grant, user)


@router.delete("/{knowledge_base_id}/grants/{user_id}", status_code=204)
async def revoke_grant(
    knowledge_base_id: str,
    user_id: str,
    session: SessionDep,
    principal: AdminDep,
) -> None:
    grant = await session.scalar(
        select(KnowledgeBaseGrant).where(
            KnowledgeBaseGrant.tenant_id == principal.tenant_id,
            KnowledgeBaseGrant.knowledge_base_id == knowledge_base_id,
            KnowledgeBaseGrant.user_id == user_id,
        )
    )
    if not grant:
        raise HTTPException(status_code=404, detail="Knowledge base grant not found")
    grant_id = grant.id
    await session.delete(grant)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="knowledge_base.revoke",
        resource_type="knowledge_base_grant",
        resource_id=grant_id,
        details={"knowledge_base_id": knowledge_base_id, "user_id": user_id},
    )
    await session.commit()
