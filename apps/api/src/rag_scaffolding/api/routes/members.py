from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, func, select, update

from rag_scaffolding.api.dependencies import AdminDep, PrincipalDep, SessionDep, SettingsDep
from rag_scaffolding.core.security import hash_password
from rag_scaffolding.models.entities import ApiKey, KnowledgeBaseGrant, Membership, TenantRole, User
from rag_scaffolding.schemas.api import MemberInvite, MemberResponse, MemberRoleUpdate
from rag_scaffolding.services.audit import record_audit
from rag_scaffolding.services.quotas import enforce_resource_quotas

router = APIRouter(prefix="/members", tags=["members"])


@router.get("", response_model=list[MemberResponse])
async def list_members(session: SessionDep, principal: PrincipalDep) -> list[MemberResponse]:
    rows = (
        await session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.tenant_id == principal.tenant_id)
            .order_by(User.display_name)
        )
    ).all()
    return [
        MemberResponse(
            user_id=user.id,
            email=user.email,
            display_name=user.display_name,
            role=membership.role,
            created_at=membership.created_at,
        )
        for membership, user in rows
    ]


@router.post("", response_model=MemberResponse, status_code=status.HTTP_201_CREATED)
async def invite_member(
    payload: MemberInvite,
    session: SessionDep,
    settings: SettingsDep,
    principal: AdminDep,
) -> MemberResponse:
    email = str(payload.email).lower()
    user = await session.scalar(select(User).where(User.email == email))
    if not user:
        user = User(
            email=email,
            display_name=payload.display_name,
            password_hash=(
                hash_password(payload.temporary_password) if payload.temporary_password else None
            ),
        )
        session.add(user)
        await session.flush()
    existing = await session.scalar(
        select(Membership).where(
            Membership.user_id == user.id,
            Membership.tenant_id == principal.tenant_id,
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="User is already a tenant member")
    await enforce_resource_quotas(
        session,
        tenant_id=principal.tenant_id,
        settings=settings,
        increments={"members": 1},
    )
    membership = Membership(
        tenant_id=principal.tenant_id,
        user_id=user.id,
        role=payload.role,
    )
    session.add(membership)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="member.invite",
        resource_type="membership",
        resource_id=membership.id,
        details={"email": email, "role": payload.role.value},
    )
    await session.commit()
    return MemberResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=membership.role,
        created_at=membership.created_at,
    )


@router.patch("/{user_id}", response_model=MemberResponse)
async def update_member_role(
    user_id: str,
    payload: MemberRoleUpdate,
    session: SessionDep,
    principal: AdminDep,
) -> MemberResponse:
    membership = await session.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.tenant_id == principal.tenant_id,
        )
    )
    if not membership:
        raise HTTPException(status_code=404, detail="Member not found")
    if payload.role == TenantRole.owner and principal.role != TenantRole.owner:
        raise HTTPException(status_code=403, detail="Only an owner can assign the owner role")
    if membership.role == TenantRole.owner and principal.role != TenantRole.owner:
        raise HTTPException(status_code=403, detail="Only an owner can change another owner")
    if user_id == principal.user_id and membership.role == TenantRole.owner:
        raise HTTPException(status_code=409, detail="Owners cannot demote themselves")
    if membership.role == TenantRole.owner and payload.role != TenantRole.owner:
        owners = await session.scalar(
            select(func.count())
            .select_from(Membership)
            .where(
                Membership.tenant_id == principal.tenant_id,
                Membership.role == TenantRole.owner,
            )
        )
        if int(owners or 0) <= 1:
            raise HTTPException(status_code=409, detail="A tenant must keep at least one owner")
    previous_role = membership.role
    membership.role = payload.role
    user = await session.get(User, user_id)
    assert user is not None
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="member.role_update",
        resource_type="membership",
        resource_id=membership.id,
        details={
            "user_id": user_id,
            "from": previous_role.value,
            "to": payload.role.value,
        },
    )
    await session.commit()
    return MemberResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=membership.role,
        created_at=membership.created_at,
    )


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(user_id: str, session: SessionDep, principal: AdminDep) -> None:
    if user_id == principal.user_id:
        raise HTTPException(status_code=409, detail="Use the leave tenant action for yourself")
    membership = await session.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.tenant_id == principal.tenant_id,
        )
    )
    if not membership:
        raise HTTPException(status_code=404, detail="Member not found")
    if membership.role == TenantRole.owner and principal.role != TenantRole.owner:
        raise HTTPException(status_code=403, detail="Only an owner can remove another owner")
    if membership.role == TenantRole.owner:
        owners = await session.scalar(
            select(func.count())
            .select_from(Membership)
            .where(
                Membership.tenant_id == principal.tenant_id,
                Membership.role == TenantRole.owner,
            )
        )
        if int(owners or 0) <= 1:
            raise HTTPException(status_code=409, detail="A tenant must keep at least one owner")
    membership_id = membership.id
    await session.execute(
        delete(KnowledgeBaseGrant).where(
            KnowledgeBaseGrant.tenant_id == principal.tenant_id,
            KnowledgeBaseGrant.user_id == user_id,
        )
    )
    await session.execute(
        update(ApiKey)
        .where(
            ApiKey.tenant_id == principal.tenant_id,
            ApiKey.user_id == user_id,
            ApiKey.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    await session.delete(membership)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="member.remove",
        resource_type="membership",
        resource_id=membership_id,
        details={"user_id": user_id},
    )
    await session.commit()
