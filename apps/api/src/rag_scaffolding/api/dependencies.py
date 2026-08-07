from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.core.config import Settings, get_settings
from rag_scaffolding.core.security import decode_access_token, hash_api_key
from rag_scaffolding.db.session import get_session, set_tenant_context
from rag_scaffolding.models.entities import ApiKey, Membership, TenantRole, User


@dataclass(frozen=True)
class Principal:
    user_id: str
    tenant_id: str
    role: TenantRole
    scopes: frozenset[str]
    via_api_key: bool = False


SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


async def get_principal(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    authorization: Annotated[str | None, Header()] = None,
    session_cookie: Annotated[str | None, Cookie(alias="rag_session")] = None,
) -> Principal:
    credential = None
    if authorization and authorization.lower().startswith("bearer "):
        credential = authorization[7:].strip()
    elif session_cookie:
        credential = session_cookie
    if not credential:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required"
        )

    if credential.startswith("rag_"):
        result = await session.execute(
            select(ApiKey).where(
                ApiKey.key_hash == hash_api_key(credential), ApiKey.revoked_at.is_(None)
            )
        )
        api_key = result.scalar_one_or_none()
        if not api_key:
            raise HTTPException(status_code=401, detail="Invalid API key")
        membership = await session.scalar(
            select(Membership).where(
                Membership.user_id == api_key.user_id, Membership.tenant_id == api_key.tenant_id
            )
        )
        if not membership:
            raise HTTPException(status_code=401, detail="API key membership no longer exists")
        api_key.last_used_at = datetime.now(UTC)
        await set_tenant_context(session, api_key.tenant_id)
        return Principal(
            api_key.user_id,
            api_key.tenant_id,
            membership.role,
            frozenset(api_key.scopes),
            True,
        )

    try:
        payload = decode_access_token(settings, credential)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired session") from exc
    user_id = str(payload["sub"])
    tenant_id = str(payload["tenant_id"])
    await set_tenant_context(session, tenant_id)
    membership = await session.scalar(
        select(Membership).where(Membership.user_id == user_id, Membership.tenant_id == tenant_id)
    )
    user = await session.get(User, user_id)
    if not membership or not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Session is no longer valid")
    request.state.tenant_id = tenant_id
    return Principal(user_id, tenant_id, membership.role, frozenset({"*"}))


PrincipalDep = Annotated[Principal, Depends(get_principal)]


def require_roles(*roles: TenantRole) -> Callable[[Principal], Awaitable[Principal]]:
    async def dependency(principal: PrincipalDep) -> Principal:
        if principal.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient role")
        return principal

    return dependency


EditorDep = Annotated[
    Principal, Depends(require_roles(TenantRole.owner, TenantRole.admin, TenantRole.editor))
]
AdminDep = Annotated[Principal, Depends(require_roles(TenantRole.owner, TenantRole.admin))]


def require_scope(scope: str) -> Callable[[Principal], Awaitable[Principal]]:
    async def dependency(principal: PrincipalDep) -> Principal:
        if "*" not in principal.scopes and scope not in principal.scopes:
            raise HTTPException(status_code=403, detail=f"Missing scope: {scope}")
        return principal

    return dependency


ChatDep = Annotated[Principal, Depends(require_scope("chat:write"))]
