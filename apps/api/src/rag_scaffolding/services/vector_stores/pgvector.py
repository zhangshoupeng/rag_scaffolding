import math
import uuid
from collections.abc import Sequence

from pgvector.sqlalchemy import Vector
from sqlalchemy import cast, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.models.entities import Chunk, Document, KnowledgeBase
from rag_scaffolding.services.vector_stores.base import (
    VectorBackendType,
    VectorHit,
    VectorIndexSpec,
    VectorQuery,
    VectorRecord,
    VectorStore,
    VectorStoreCapabilities,
    VectorStoreError,
    VectorStoreHealth,
    validate_vector,
)


class PgVectorStore(VectorStore):
    backend_type = VectorBackendType.pgvector
    capabilities = VectorStoreCapabilities(metadata_filtering=True)
    stores_vectors_in_chunks = True

    async def ensure_index(self, session: AsyncSession, spec: VectorIndexSpec) -> None:
        if spec.dimensions > 2000:
            raise VectorStoreError("pgvector HNSW indexes support at most 2000 vector dimensions")
        if not session.bind or session.bind.dialect.name != "postgresql":
            return
        if spec.metric != "cosine":
            raise VectorStoreError(f"Unsupported pgvector metric: {spec.metric}")
        table_owner = await session.scalar(
            text(
                "SELECT pg_get_userbyid(c.relowner) = CURRENT_USER "
                "FROM pg_class AS c "
                "JOIN pg_namespace AS n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relname = 'chunks'"
            )
        )
        if not table_owner:
            # The runtime role is intentionally not allowed to execute DDL.
            # PostgreSQL still performs exact vector scans when no HNSW index
            # exists; a privileged migration or maintenance job can create it.
            return
        if spec.profile_id:
            profile_id = str(uuid.UUID(spec.profile_id))
            suffix = profile_id.replace("-", "")
            predicate = f"embedding_profile_id = '{profile_id}'"
        else:
            suffix = "default"
            predicate = "embedding_profile_id IS NULL"
        m = _bounded_int(spec.index_config, "m", 16, minimum=2, maximum=100)
        ef_construction = _bounded_int(
            spec.index_config, "ef_construction", 64, minimum=4, maximum=1000
        )
        await session.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS ix_chunks_hnsw_{suffix} "
                f"ON chunks USING hnsw ((embedding::vector({spec.dimensions})) "
                f"vector_cosine_ops) WITH (m = {m}, ef_construction = {ef_construction}) "
                f"WHERE {predicate}"
            )
        )

    async def upsert(
        self,
        session: AsyncSession,
        spec: VectorIndexSpec,
        records: Sequence[VectorRecord],
    ) -> None:
        del session
        for record in records:
            validate_vector(record, spec.dimensions)

    async def search(
        self, session: AsyncSession, spec: VectorIndexSpec, query: VectorQuery
    ) -> list[VectorHit]:
        if not query.knowledge_base_ids:
            return []
        base = (
            select(Chunk)
            .join(Document, Document.active_version_id == Chunk.document_version_id)
            .join(KnowledgeBase, KnowledgeBase.id == Chunk.knowledge_base_id)
            .where(
                Chunk.tenant_id == query.tenant_id,
                Chunk.knowledge_base_id.in_(query.knowledge_base_ids),
                Chunk.embedding_profile_id == spec.profile_id,
                Chunk.embedding.is_not(None),
                Document.tenant_id == query.tenant_id,
                Document.deleted_at.is_(None),
                KnowledgeBase.tenant_id == query.tenant_id,
                KnowledgeBase.status == "active",
            )
        )
        if session.bind and session.bind.dialect.name == "postgresql":
            vector_column = cast(Chunk.embedding, Vector(spec.dimensions))
            distance = vector_column.cosine_distance(query.vector)
            rows = (
                await session.execute(
                    base.add_columns((1 - distance).label("score"))
                    .order_by(distance)
                    .limit(query.limit)
                )
            ).all()
            return [VectorHit(chunk.id, float(score)) for chunk, score in rows]

        chunks = list((await session.scalars(base.limit(10000))).all())
        hits = [
            VectorHit(chunk.id, _cosine(query.vector, list(chunk.embedding or [])))
            for chunk in chunks
        ]
        hits.sort(key=lambda item: item.score, reverse=True)
        return hits[: query.limit]

    async def delete_version(
        self, session: AsyncSession, spec: VectorIndexSpec, document_version_id: str
    ) -> None:
        del session, spec, document_version_id

    async def health(self, session: AsyncSession) -> VectorStoreHealth:
        try:
            await session.execute(text("SELECT 1"))
        except Exception as exc:
            return VectorStoreHealth(False, f"Database unavailable: {exc}")
        return VectorStoreHealth(True, "PostgreSQL connection is ready")


def _cosine(left: list[float], right: list[float]) -> float:
    size = min(len(left), len(right))
    if not size:
        return 0
    dot = sum(left[index] * right[index] for index in range(size))
    left_norm = math.sqrt(sum(value * value for value in left[:size])) or 1
    right_norm = math.sqrt(sum(value * value for value in right[:size])) or 1
    return dot / (left_norm * right_norm)


def _bounded_int(
    config: dict[str, object], key: str, default: int, *, minimum: int, maximum: int
) -> int:
    raw = config.get(key, default)
    try:
        value = int(raw) if isinstance(raw, (int, float, str)) else default
    except (TypeError, ValueError):
        value = default
    return min(maximum, max(minimum, value))
