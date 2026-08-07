from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from rag_scaffolding.api.dependencies import AdminDep, PrincipalDep, SessionDep
from rag_scaffolding.core.config import get_settings
from rag_scaffolding.core.security import SecretCipher
from rag_scaffolding.models.entities import (
    EmbeddingProfile,
    ProviderConfig,
    VectorBackendConfig,
)
from rag_scaffolding.schemas.api import (
    EmbeddingProfileCreate,
    EmbeddingProfileResponse,
    ProviderCreate,
    ProviderResponse,
)
from rag_scaffolding.services.audit import record_audit
from rag_scaffolding.services.vector_stores import VectorStoreError
from rag_scaffolding.services.vector_stores.registry import resolve_vector_store

router = APIRouter(prefix="/providers", tags=["providers"])


def _provider_response(item: ProviderConfig) -> ProviderResponse:
    return ProviderResponse(
        id=item.id,
        name=item.name,
        provider_type=item.provider_type,
        base_url=item.base_url,
        capabilities=item.capabilities,
        extra=item.extra,
        has_api_key=bool(item.api_key_encrypted),
    )


@router.get("", response_model=list[ProviderResponse])
async def list_providers(session: SessionDep, principal: PrincipalDep) -> list[ProviderResponse]:
    items = (
        await session.scalars(
            select(ProviderConfig)
            .where(ProviderConfig.tenant_id == principal.tenant_id)
            .order_by(ProviderConfig.name)
        )
    ).all()
    return [_provider_response(item) for item in items]


@router.post("", response_model=ProviderResponse, status_code=status.HTTP_201_CREATED)
async def create_provider(
    payload: ProviderCreate, session: SessionDep, principal: AdminDep
) -> ProviderResponse:
    cipher = SecretCipher(get_settings())
    item = ProviderConfig(
        tenant_id=principal.tenant_id,
        name=payload.name,
        provider_type=payload.provider_type,
        base_url=str(payload.base_url).rstrip("/"),
        api_key_encrypted=cipher.encrypt(payload.api_key) if payload.api_key else None,
        capabilities=list(payload.capabilities),
        extra=payload.extra,
    )
    session.add(item)
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="provider.create",
        resource_type="provider",
        resource_id=item.id,
    )
    await session.commit()
    await session.refresh(item)
    return _provider_response(item)


@router.delete("/{provider_id}", status_code=204)
async def delete_provider(provider_id: str, session: SessionDep, principal: AdminDep) -> None:
    item = await session.scalar(
        select(ProviderConfig).where(
            ProviderConfig.id == provider_id, ProviderConfig.tenant_id == principal.tenant_id
        )
    )
    if not item:
        raise HTTPException(status_code=404, detail="Provider not found")
    await session.delete(item)
    await session.commit()


@router.get("/embedding-profiles", response_model=list[EmbeddingProfileResponse])
async def list_embedding_profiles(
    session: SessionDep, principal: PrincipalDep
) -> list[EmbeddingProfile]:
    return list(
        (
            await session.scalars(
                select(EmbeddingProfile)
                .where(EmbeddingProfile.tenant_id == principal.tenant_id)
                .order_by(EmbeddingProfile.name)
            )
        ).all()
    )


@router.post("/embedding-profiles", response_model=EmbeddingProfileResponse, status_code=201)
async def create_embedding_profile(
    payload: EmbeddingProfileCreate, session: SessionDep, principal: AdminDep
) -> EmbeddingProfile:
    if payload.provider_id:
        provider = await session.scalar(
            select(ProviderConfig).where(
                ProviderConfig.id == payload.provider_id,
                ProviderConfig.tenant_id == principal.tenant_id,
            )
        )
        if not provider or "embedding" not in provider.capabilities:
            raise HTTPException(status_code=400, detail="Embedding provider is invalid")
    if payload.vector_backend_id:
        backend = await session.scalar(
            select(VectorBackendConfig).where(
                VectorBackendConfig.id == payload.vector_backend_id,
                VectorBackendConfig.tenant_id == principal.tenant_id,
                VectorBackendConfig.enabled.is_(True),
            )
        )
        if not backend:
            raise HTTPException(status_code=400, detail="Vector backend is invalid")
    item = EmbeddingProfile(tenant_id=principal.tenant_id, **payload.model_dump())
    session.add(item)
    await session.flush()
    try:
        binding = await resolve_vector_store(session, tenant_id=principal.tenant_id, profile=item)
        await binding.store.ensure_index(session, binding.spec)
        await session.commit()
    except VectorStoreError as exc:
        await session.rollback()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    await session.refresh(item)
    return item
