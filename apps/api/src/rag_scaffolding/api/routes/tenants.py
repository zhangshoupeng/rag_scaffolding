from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from rag_scaffolding.api.dependencies import AdminDep, PrincipalDep, SessionDep
from rag_scaffolding.db.session import set_tenant_context
from rag_scaffolding.models.entities import (
    ApiKey,
    KnowledgeBaseGrant,
    Membership,
    Tenant,
    TenantRole,
)
from rag_scaffolding.schemas.api import TenantCreate, TenantSummary, TenantUpdate
from rag_scaffolding.services.audit import record_audit

router = APIRouter(prefix="/tenants", tags=["tenants"])


@router.post("", response_model=TenantSummary, status_code=status.HTTP_201_CREATED)
async def create_tenant(
    payload: TenantCreate, session: SessionDep, principal: PrincipalDep
) -> TenantSummary:
    if await session.scalar(select(Tenant.id).where(Tenant.slug == payload.slug)):
        raise HTTPException(status_code=409, detail="Tenant slug is already in use")
    item = Tenant(name=payload.name, slug=payload.slug)
    session.add(item)
    await session.flush()
    membership = Membership(tenant_id=item.id, user_id=principal.user_id, role=TenantRole.owner)
    session.add(membership)
    await set_tenant_context(session, item.id)
    record_audit(
        session,
        tenant_id=item.id,
        actor_user_id=principal.user_id,
        action="tenant.create",
        resource_type="tenant",
        resource_id=item.id,
        details={"name": item.name, "slug": item.slug},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Tenant slug is already in use") from exc
    return TenantSummary(id=item.id, name=item.name, slug=item.slug, role=membership.role)


@router.patch("/current", response_model=TenantSummary)
async def update_current_tenant(
    payload: TenantUpdate, session: SessionDep, principal: AdminDep
) -> TenantSummary:
    item = await session.get(Tenant, principal.tenant_id)
    if not item:
        raise HTTPException(status_code=404, detail="Tenant not found")
    previous = {"name": item.name, "slug": item.slug}
    item.name = payload.name
    item.slug = payload.slug
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="tenant.update",
        resource_type="tenant",
        resource_id=item.id,
        details={"before": previous, "after": payload.model_dump()},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Tenant slug is already in use") from exc
    return TenantSummary(id=item.id, name=item.name, slug=item.slug, role=principal.role)


@router.delete("/current/membership", status_code=status.HTTP_204_NO_CONTENT)
async def leave_current_tenant(session: SessionDep, principal: PrincipalDep) -> None:
    membership = await session.scalar(
        select(Membership).where(
            Membership.tenant_id == principal.tenant_id,
            Membership.user_id == principal.user_id,
        )
    )
    if not membership:
        raise HTTPException(status_code=404, detail="Membership not found")
    if membership.role == TenantRole.owner:
        other_owner = await session.scalar(
            select(Membership.id).where(
                Membership.tenant_id == principal.tenant_id,
                Membership.role == TenantRole.owner,
                Membership.user_id != principal.user_id,
            )
        )
        if not other_owner:
            raise HTTPException(
                status_code=409, detail="Assign another owner before leaving this tenant"
            )
    await session.execute(
        delete(KnowledgeBaseGrant).where(
            KnowledgeBaseGrant.tenant_id == principal.tenant_id,
            KnowledgeBaseGrant.user_id == principal.user_id,
        )
    )
    await session.execute(
        update(ApiKey)
        .where(
            ApiKey.tenant_id == principal.tenant_id,
            ApiKey.user_id == principal.user_id,
            ApiKey.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    membership_id = membership.id
    await session.delete(membership)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="tenant.leave",
        resource_type="membership",
        resource_id=membership_id,
    )
    await session.commit()
