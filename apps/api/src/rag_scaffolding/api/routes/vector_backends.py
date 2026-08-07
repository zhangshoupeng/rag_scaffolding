from dataclasses import asdict

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from rag_scaffolding.api.dependencies import AdminDep, PrincipalDep, SessionDep
from rag_scaffolding.core.config import get_settings
from rag_scaffolding.core.security import SecretCipher
from rag_scaffolding.models.entities import VectorBackendConfig
from rag_scaffolding.schemas.api import (
    VectorBackendCreate,
    VectorBackendHealth,
    VectorBackendResponse,
)
from rag_scaffolding.services.audit import record_audit
from rag_scaffolding.services.vector_stores import VectorStoreError, vector_store
from rag_scaffolding.services.vector_stores.registry import vector_capabilities

router = APIRouter(prefix="/vector-backends", tags=["vector-backends"])


def _response(item: VectorBackendConfig) -> VectorBackendResponse:
    return VectorBackendResponse(
        id=item.id,
        name=item.name,
        backend_type=item.backend_type,
        endpoint=item.endpoint,
        collection_prefix=item.collection_prefix,
        config=item.config,
        enabled=item.enabled,
        has_api_key=bool(item.api_key_encrypted),
        capabilities=asdict(vector_capabilities(item.backend_type)),
    )


@router.get("", response_model=list[VectorBackendResponse])
async def list_vector_backends(
    session: SessionDep, principal: PrincipalDep
) -> list[VectorBackendResponse]:
    items = (
        await session.scalars(
            select(VectorBackendConfig)
            .where(VectorBackendConfig.tenant_id == principal.tenant_id)
            .order_by(VectorBackendConfig.name)
        )
    ).all()
    return [_response(item) for item in items]


@router.post("", response_model=VectorBackendResponse, status_code=status.HTTP_201_CREATED)
async def create_vector_backend(
    payload: VectorBackendCreate, session: SessionDep, principal: AdminDep
) -> VectorBackendResponse:
    cipher = SecretCipher(get_settings())
    item = VectorBackendConfig(
        tenant_id=principal.tenant_id,
        name=payload.name,
        backend_type=payload.backend_type,
        endpoint=str(payload.endpoint).rstrip("/") if payload.endpoint else None,
        api_key_encrypted=cipher.encrypt(payload.api_key) if payload.api_key else None,
        collection_prefix=payload.collection_prefix,
        config=payload.config,
    )
    session.add(item)
    await session.flush()
    record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="vector_backend.create",
        resource_type="vector_backend",
        resource_id=item.id,
    )
    await session.commit()
    await session.refresh(item)
    return _response(item)


@router.get("/{backend_id}/health", response_model=VectorBackendHealth)
async def check_vector_backend(
    backend_id: str, session: SessionDep, principal: PrincipalDep
) -> VectorBackendHealth:
    item = await session.scalar(
        select(VectorBackendConfig).where(
            VectorBackendConfig.id == backend_id,
            VectorBackendConfig.tenant_id == principal.tenant_id,
        )
    )
    if not item:
        raise HTTPException(status_code=404, detail="Vector backend not found")
    try:
        health = await vector_store(item).health(session)
    except VectorStoreError as exc:
        health_detail = str(exc)
        return VectorBackendHealth(
            backend_id=item.id,
            backend_type=item.backend_type,
            ok=False,
            detail=health_detail,
        )
    return VectorBackendHealth(
        backend_id=item.id,
        backend_type=item.backend_type,
        ok=health.ok,
        detail=health.detail,
    )


@router.delete("/{backend_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vector_backend(backend_id: str, session: SessionDep, principal: AdminDep) -> None:
    item = await session.scalar(
        select(VectorBackendConfig).where(
            VectorBackendConfig.id == backend_id,
            VectorBackendConfig.tenant_id == principal.tenant_id,
        )
    )
    if not item:
        raise HTTPException(status_code=404, detail="Vector backend not found")
    await session.delete(item)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=409, detail="Vector backend is used by an embedding profile"
        ) from exc
