import re
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.core.config import get_settings
from rag_scaffolding.core.security import SecretCipher
from rag_scaffolding.models.entities import EmbeddingProfile, VectorBackendConfig
from rag_scaffolding.services.vector_stores.base import (
    VectorBackendType,
    VectorIndexSpec,
    VectorStore,
    VectorStoreCapabilities,
    VectorStoreError,
)
from rag_scaffolding.services.vector_stores.milvus import MilvusVectorStore
from rag_scaffolding.services.vector_stores.opensearch import OpenSearchVectorStore
from rag_scaffolding.services.vector_stores.pgvector import PgVectorStore
from rag_scaffolding.services.vector_stores.qdrant import QdrantVectorStore


@dataclass(frozen=True)
class VectorStoreBinding:
    store: VectorStore
    spec: VectorIndexSpec
    config: VectorBackendConfig | None


def vector_store(
    config: VectorBackendConfig | None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> VectorStore:
    if config is None or config.backend_type == VectorBackendType.pgvector:
        return PgVectorStore()
    if not config.enabled:
        raise VectorStoreError(f"Vector backend '{config.name}' is disabled")
    if not config.endpoint:
        raise VectorStoreError(f"Vector backend '{config.name}' has no endpoint")
    api_key = _decrypt_api_key(config.api_key_encrypted) if config.api_key_encrypted else None
    match config.backend_type:
        case VectorBackendType.qdrant:
            return QdrantVectorStore(
                endpoint=config.endpoint,
                api_key=api_key,
                config=config.config,
                transport=transport,
            )
        case VectorBackendType.milvus:
            return MilvusVectorStore(
                endpoint=config.endpoint,
                api_key=api_key,
                config=config.config,
                transport=transport,
            )
        case VectorBackendType.opensearch:
            return OpenSearchVectorStore(
                endpoint=config.endpoint,
                api_key=api_key,
                config=config.config,
                transport=transport,
            )
        case _:
            raise VectorStoreError(f"Unsupported vector backend: {config.backend_type}")


async def resolve_vector_store(
    session: AsyncSession,
    *,
    tenant_id: str,
    profile: EmbeddingProfile | None,
) -> VectorStoreBinding:
    config = None
    if profile and profile.vector_backend_id:
        config = await session.scalar(
            select(VectorBackendConfig).where(
                VectorBackendConfig.id == profile.vector_backend_id,
                VectorBackendConfig.tenant_id == tenant_id,
            )
        )
        if not config:
            raise VectorStoreError("Embedding profile references an unavailable vector backend")
    store = vector_store(config)
    prefix = config.collection_prefix if config else "rag"
    profile_key = profile.id.replace("-", "") if profile else "default"
    collection = _collection_name(prefix, profile_key)
    return VectorStoreBinding(
        store=store,
        spec=VectorIndexSpec(
            tenant_id=tenant_id,
            profile_id=profile.id if profile else None,
            dimensions=profile.dimensions if profile else 384,
            metric=profile.metric if profile else "cosine",
            collection_name=collection,
            index_config=profile.index_config if profile else {},
        ),
        config=config,
    )


def _collection_name(prefix: str, profile_key: str) -> str:
    safe_prefix = re.sub(r"[^a-z0-9_]", "_", prefix.lower()).strip("_") or "rag"
    return f"{safe_prefix}_{profile_key}"[:120]


def vector_capabilities(backend_type: str) -> VectorStoreCapabilities:
    match backend_type:
        case VectorBackendType.pgvector:
            return PgVectorStore.capabilities
        case VectorBackendType.qdrant:
            return QdrantVectorStore.capabilities
        case VectorBackendType.milvus:
            return MilvusVectorStore.capabilities
        case VectorBackendType.opensearch:
            return OpenSearchVectorStore.capabilities
        case _:
            raise VectorStoreError(f"Unsupported vector backend: {backend_type}")


def _decrypt_api_key(encrypted: str) -> str:
    try:
        return SecretCipher(get_settings()).decrypt(encrypted)
    except ValueError as exc:
        raise VectorStoreError("Unable to decrypt vector backend credential") from exc
