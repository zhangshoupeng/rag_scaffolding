from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.services.vector_stores.base import (
    VectorBackendType,
    VectorHit,
    VectorIndexSpec,
    VectorQuery,
    VectorRecord,
    VectorStore,
    VectorStoreCapabilities,
    VectorStoreHealth,
    validate_vector,
)
from rag_scaffolding.services.vector_stores.http import HttpVectorStore


class QdrantVectorStore(HttpVectorStore, VectorStore):
    backend_type = VectorBackendType.qdrant
    capabilities = VectorStoreCapabilities(
        metadata_filtering=True, sparse_vectors=True, payload_indexes=True
    )

    async def ensure_index(self, session: AsyncSession, spec: VectorIndexSpec) -> None:
        del session
        response = await self._request(
            "GET", f"/collections/{spec.collection_name}", allow_not_found=True
        )
        if response.status_code == 404:
            hnsw: dict[str, object] = {
                key: spec.index_config[key]
                for key in ("m", "full_scan_threshold")
                if key in spec.index_config
            }
            if "ef_construction" in spec.index_config:
                hnsw["ef_construct"] = spec.index_config["ef_construction"]
            elif "ef_construct" in spec.index_config:
                hnsw["ef_construct"] = spec.index_config["ef_construct"]
            body: dict[str, object] = {
                "vectors": {"size": spec.dimensions, "distance": spec.metric.capitalize()}
            }
            if hnsw:
                body["hnsw_config"] = hnsw
            await self._request("PUT", f"/collections/{spec.collection_name}", json=body)
        for field_name in ("tenant_id", "knowledge_base_id", "document_version_id"):
            await self._request(
                "PUT",
                f"/collections/{spec.collection_name}/index?wait=true",
                json={"field_name": field_name, "field_schema": "keyword"},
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
        if not records:
            return
        await self._request(
            "PUT",
            f"/collections/{spec.collection_name}/points?wait=true",
            json={
                "points": [
                    {
                        "id": record.chunk_id,
                        "vector": record.vector,
                        "payload": {
                            "tenant_id": record.tenant_id,
                            "knowledge_base_id": record.knowledge_base_id,
                            "document_version_id": record.document_version_id,
                        },
                    }
                    for record in records
                ]
            },
        )

    async def search(
        self, session: AsyncSession, spec: VectorIndexSpec, query: VectorQuery
    ) -> list[VectorHit]:
        del session
        response = await self._request(
            "POST",
            f"/collections/{spec.collection_name}/points/query",
            json={
                "query": query.vector,
                "filter": {
                    "must": [
                        {"key": "tenant_id", "match": {"value": query.tenant_id}},
                        {
                            "key": "knowledge_base_id",
                            "match": {"any": query.knowledge_base_ids},
                        },
                    ]
                },
                "limit": query.limit,
                "with_payload": False,
            },
        )
        result = response.json().get("result", {})
        points = result.get("points", []) if isinstance(result, dict) else result
        return [VectorHit(str(item["id"]), float(item["score"])) for item in points]

    async def delete_version(
        self, session: AsyncSession, spec: VectorIndexSpec, document_version_id: str
    ) -> None:
        del session
        await self._request(
            "POST",
            f"/collections/{spec.collection_name}/points/delete?wait=true",
            json={
                "filter": {
                    "must": [
                        {
                            "key": "document_version_id",
                            "match": {"value": document_version_id},
                        }
                    ]
                }
            },
        )

    async def health(self, session: AsyncSession) -> VectorStoreHealth:
        del session
        try:
            await self._request("GET", "/readyz")
        except Exception as exc:
            return VectorStoreHealth(False, str(exc))
        return VectorStoreHealth(True, "Qdrant is ready")
