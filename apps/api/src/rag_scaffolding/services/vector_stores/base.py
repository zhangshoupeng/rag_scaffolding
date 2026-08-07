import enum
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession


class VectorBackendType(enum.StrEnum):
    pgvector = "pgvector"
    qdrant = "qdrant"
    milvus = "milvus"
    opensearch = "opensearch"


class VectorStoreError(RuntimeError):
    pass


@dataclass(frozen=True)
class VectorStoreCapabilities:
    metadata_filtering: bool = True
    native_hybrid_search: bool = False
    sparse_vectors: bool = False
    payload_indexes: bool = False


@dataclass(frozen=True)
class VectorIndexSpec:
    tenant_id: str
    profile_id: str | None
    dimensions: int
    metric: str = "cosine"
    collection_name: str = "rag_default"
    index_config: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class VectorRecord:
    chunk_id: str
    vector: list[float]
    tenant_id: str
    knowledge_base_id: str
    document_version_id: str


@dataclass(frozen=True)
class VectorQuery:
    vector: list[float]
    tenant_id: str
    knowledge_base_ids: list[str]
    limit: int


@dataclass(frozen=True)
class VectorHit:
    chunk_id: str
    score: float


@dataclass(frozen=True)
class VectorStoreHealth:
    ok: bool
    detail: str


class VectorStore(ABC):
    backend_type: VectorBackendType
    capabilities: VectorStoreCapabilities
    stores_vectors_in_chunks: bool = False

    @abstractmethod
    async def ensure_index(self, session: AsyncSession, spec: VectorIndexSpec) -> None: ...

    @abstractmethod
    async def upsert(
        self,
        session: AsyncSession,
        spec: VectorIndexSpec,
        records: Sequence[VectorRecord],
    ) -> None: ...

    @abstractmethod
    async def search(
        self, session: AsyncSession, spec: VectorIndexSpec, query: VectorQuery
    ) -> list[VectorHit]: ...

    @abstractmethod
    async def delete_version(
        self, session: AsyncSession, spec: VectorIndexSpec, document_version_id: str
    ) -> None: ...

    @abstractmethod
    async def health(self, session: AsyncSession) -> VectorStoreHealth: ...


def validate_vector(record: VectorRecord, dimensions: int) -> None:
    if len(record.vector) != dimensions:
        raise VectorStoreError(
            f"Vector dimension mismatch for chunk {record.chunk_id}: "
            f"expected {dimensions}, got {len(record.vector)}"
        )
