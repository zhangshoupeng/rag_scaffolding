from datetime import UTC, datetime
from typing import Any, cast

from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select

from rag_scaffolding.api.dependencies import (
    AdminDep,
    Principal,
    PrincipalDep,
    SessionDep,
    SettingsDep,
)
from rag_scaffolding.core.security import (
    create_access_token,
    generate_api_key,
    hash_api_key,
    hash_password,
    verify_password,
)
from rag_scaffolding.db.session import set_tenant_context
from rag_scaffolding.models.entities import ApiKey, Membership, Tenant, TenantRole, User
from rag_scaffolding.schemas.api import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyResponse,
    BootstrapRequest,
    LoginRequest,
    PrincipalResponse,
    TenantSummary,
)
from rag_scaffolding.services.audit import record_audit

router = APIRouter(prefix="/auth", tags=["auth"])
oauth = OAuth()


@router.get("/status")
async def auth_status(session: SessionDep) -> dict[str, bool]:
    initialized = bool(await session.scalar(select(func.count()).select_from(User)))
    return {"initialized": initialized}


def _oidc_client(settings: SettingsDep) -> Any:
    if not settings.oidc_issuer or not settings.oidc_client_id:
        raise HTTPException(status_code=404, detail="OIDC is not configured")
    client = oauth.create_client("enterprise_oidc")
    if client is None:
        client = oauth.register(
            name="enterprise_oidc",
            client_id=settings.oidc_client_id,
            client_secret=settings.oidc_client_secret,
            server_metadata_url=f"{settings.oidc_issuer.rstrip('/')}/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )
    return client


@router.get("/oidc/login")
async def oidc_login(request: Request, settings: SettingsDep) -> Response:
    client = _oidc_client(settings)
    return cast(Response, await client.authorize_redirect(request, settings.oidc_redirect_uri))


@router.get("/oidc/callback")
async def oidc_callback(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
) -> Response:
    client = _oidc_client(settings)
    token = await client.authorize_access_token(request)
    userinfo = token.get("userinfo") or await client.userinfo(token=token)
    email = str(userinfo.get("email", "")).lower()
    if not email or not userinfo.get("email_verified", True):
        raise HTTPException(status_code=403, detail="OIDC provider did not return a verified email")
    user = await session.scalar(select(User).where(User.email == email, User.is_active.is_(True)))
    if not user:
        raise HTTPException(
            status_code=403, detail="Ask a tenant administrator to invite this account"
        )
    membership = await session.scalar(
        select(Membership).where(Membership.user_id == user.id).order_by(Membership.created_at)
    )
    if not membership:
        raise HTTPException(status_code=403, detail="Account has no tenant membership")
    access_token = create_access_token(
        settings,
        user_id=user.id,
        tenant_id=membership.tenant_id,
        role=membership.role.value,
    )
    response = RedirectResponse(settings.frontend_url)
    _set_session_cookie(response, access_token, settings)
    return response


async def _principal_response(session: SessionDep, principal: Principal) -> PrincipalResponse:
    user = await session.get(User, principal.user_id)
    rows = (
        await session.execute(
            select(Tenant, Membership.role)
            .join(Membership, Membership.tenant_id == Tenant.id)
            .where(Membership.user_id == principal.user_id)
            .order_by(Tenant.name)
        )
    ).all()
    assert user is not None
    return PrincipalResponse(
        user_id=user.id,
        tenant_id=principal.tenant_id,
        email=user.email,
        display_name=user.display_name,
        role=principal.role,
        tenants=[TenantSummary(id=t.id, name=t.name, slug=t.slug, role=role) for t, role in rows],
    )


def _set_session_cookie(response: Response, token: str, settings: SettingsDep) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.access_token_minutes * 60,
        httponly=True,
        secure=settings.env == "production",
        samesite="lax",
        path="/",
    )


@router.post("/bootstrap", response_model=PrincipalResponse, status_code=status.HTTP_201_CREATED)
async def bootstrap(
    payload: BootstrapRequest,
    response: Response,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
) -> PrincipalResponse:
    if await session.scalar(select(func.count()).select_from(User)):
        raise HTTPException(status_code=409, detail="Platform is already initialized")
    tenant = Tenant(name=payload.tenant_name, slug=payload.tenant_slug)
    user = User(
        email=str(payload.email).lower(),
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
    )
    session.add_all([tenant, user])
    await session.flush()
    membership = Membership(tenant_id=tenant.id, user_id=user.id, role=TenantRole.owner)
    session.add(membership)
    await set_tenant_context(session, tenant.id)
    record_audit(
        session,
        tenant_id=tenant.id,
        actor_user_id=user.id,
        action="platform.bootstrap",
        resource_type="tenant",
        resource_id=tenant.id,
        ip_address=request.client.host if request.client else None,
    )
    await session.commit()
    token = create_access_token(
        settings, user_id=user.id, tenant_id=tenant.id, role=membership.role.value
    )
    _set_session_cookie(response, token, settings)
    return PrincipalResponse(
        user_id=user.id,
        tenant_id=tenant.id,
        email=user.email,
        display_name=user.display_name,
        role=membership.role,
        tenants=[
            TenantSummary(id=tenant.id, name=tenant.name, slug=tenant.slug, role=membership.role)
        ],
    )


@router.post("/login", response_model=PrincipalResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> PrincipalResponse:
    user = await session.scalar(select(User).where(User.email == str(payload.email).lower()))
    if (
        not user
        or not user.password_hash
        or not verify_password(payload.password, user.password_hash)
    ):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    memberships = (
        await session.scalars(
            select(Membership).where(Membership.user_id == user.id).order_by(Membership.created_at)
        )
    ).all()
    membership = next(
        (item for item in memberships if item.tenant_id == payload.tenant_id),
        memberships[0] if memberships and payload.tenant_id is None else None,
    )
    if not membership:
        raise HTTPException(status_code=403, detail="No access to the requested tenant")
    token = create_access_token(
        settings, user_id=user.id, tenant_id=membership.tenant_id, role=membership.role.value
    )
    _set_session_cookie(response, token, settings)
    principal = Principal(
        user_id=user.id,
        tenant_id=membership.tenant_id,
        role=membership.role,
        scopes=frozenset({"*"}),
    )
    return await _principal_response(session, principal)


@router.get("/me", response_model=PrincipalResponse)
async def me(session: SessionDep, principal: PrincipalDep) -> PrincipalResponse:
    return await _principal_response(session, principal)


@router.post("/switch/{tenant_id}", response_model=PrincipalResponse)
async def switch_tenant(
    tenant_id: str,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
) -> PrincipalResponse:
    membership = await session.scalar(
        select(Membership).where(
            Membership.user_id == principal.user_id, Membership.tenant_id == tenant_id
        )
    )
    if not membership:
        raise HTTPException(status_code=403, detail="No access to the requested tenant")
    token = create_access_token(
        settings, user_id=principal.user_id, tenant_id=tenant_id, role=membership.role.value
    )
    _set_session_cookie(response, token, settings)
    switched = Principal(
        user_id=principal.user_id,
        tenant_id=tenant_id,
        role=membership.role,
        scopes=frozenset({"*"}),
    )
    return await _principal_response(session, switched)


@router.post("/logout", status_code=204)
async def logout(response: Response, settings: SettingsDep) -> None:
    response.delete_cookie(settings.session_cookie_name, path="/")


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201)
async def create_api_key(
    payload: ApiKeyCreate, session: SessionDep, principal: AdminDep
) -> ApiKeyCreated:
    raw = generate_api_key()
    item = ApiKey(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        name=payload.name,
        key_prefix=raw[:12],
        key_hash=hash_api_key(raw),
        scopes=payload.scopes,
    )
    session.add(item)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="api_key.create",
        resource_type="api_key",
        resource_id=item.id,
    )
    await session.commit()
    return ApiKeyCreated(
        id=item.id, name=item.name, key=raw, key_prefix=item.key_prefix, scopes=item.scopes
    )


@router.get("/api-keys", response_model=list[ApiKeyResponse])
async def list_api_keys(session: SessionDep, principal: AdminDep) -> list[ApiKey]:
    return list(
        (
            await session.scalars(
                select(ApiKey)
                .where(ApiKey.tenant_id == principal.tenant_id)
                .order_by(ApiKey.created_at.desc())
            )
        ).all()
    )


@router.delete("/api-keys/{key_id}", status_code=204)
async def revoke_api_key(key_id: str, session: SessionDep, principal: AdminDep) -> None:
    item = await session.scalar(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.tenant_id == principal.tenant_id)
    )
    if not item:
        raise HTTPException(status_code=404, detail="API key not found")
    if item.revoked_at is not None:
        raise HTTPException(status_code=409, detail="API key is already revoked")
    item.revoked_at = datetime.now(UTC)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="api_key.revoke",
        resource_type="api_key",
        resource_id=item.id,
    )
    await session.commit()
