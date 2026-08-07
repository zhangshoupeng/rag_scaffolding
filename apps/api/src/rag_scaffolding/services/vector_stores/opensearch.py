import json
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
    VectorStoreError,
    VectorStoreHealth,
    validate_vector,
)
from rag_scaffolding.services.vector_stores.http import HttpVectorStore


class OpenSearchVectorStore(HttpVectorStore, VectorStore):
    backend_type = VectorBackendType.opensearch
    capabilities = VectorStoreCapabilities(metadata_filtering=True, native_hybrid_search=True)

    async def ensure_index(self, session: AsyncSession, spec: VectorIndexSpec) -> None:
        del session
        response = await self._request("HEAD", f"/{spec.collection_name}", allow_not_found=True)
        if response.status_code != 404:
            return
        engine = str(spec.index_config.get("engine", "lucene"))
        method_parameters = {
            "m": _int_value(spec.index_config.get("m"), 16),
            "ef_construction": _int_value(spec.index_config.get("ef_construction"), 100),
        }
        await self._request(
            "PUT",
            f"/{spec.collection_name}",
            json={
                "settings": {
                    "index": {
                        "knn": True,
                        "number_of_shards": _int_value(spec.index_config.get("shards"), 1),
                        "number_of_replicas": _int_value(spec.index_config.get("replicas"), 1),
                    }
                },
                "mappings": {
                    "properties": {
                        "embedding": {
                            "type": "knn_vector",
                            "dimension": spec.dimensions,
                            "method": {
                                "name": "hnsw",
                                "space_type": "cosinesimil",
                                "engine": engine,
                                "parameters": method_parameters,
                            },
                        },
                        "tenant_id": {"type": "keyword"},
                        "knowledge_base_id": {"type": "keyword"},
                        "document_version_id": {"type": "keyword"},
                    }
                },
            },
        )

    async def upsert(
        self,
        session: AsyncSession,
        spec: VectorIndexSpec,
        records: Sequence[VectorRecord],
    ) -> None:
        del session
        if not records:
            return
        lines: list[str] = []
        for record in records:
            validate_vector(record, spec.dimensions)
            lines.extend(
                [
                    json.dumps({"index": {"_index": spec.collection_name, "_id": record.chunk_id}}),
                    json.dumps(
                        {
                            "embedding": record.vector,
                            "tenant_id": record.tenant_id,
                            "knowledge_base_id": record.knowledge_base_id,
                            "document_version_id": record.document_version_id,
                        }
                    ),
                ]
            )
        response = await self._request(
            "POST",
            "/_bulk?refresh=wait_for",
            content=("\n".join(lines) + "\n").encode(),
            headers={"Content-Type": "application/x-ndjson"},
        )
        payload = response.json()
        if payload.get("errors"):
            raise VectorStoreError("OpenSearch bulk indexing reported item errors")

    async def search(
        self, session: AsyncSession, spec: VectorIndexSpec, query: VectorQuery
    ) -> list[VectorHit]:
        del session
        response = await self._request(
            "POST",
            f"/{spec.collection_name}/_search",
            json={
                "size": query.limit,
                "_source": False,
                "query": {
                    "knn": {
                        "embedding": {
                            "vector": query.vector,
                            "k": query.limit,
                            "filter": {
                                "bool": {
                                    "filter": [
                                        {"term": {"tenant_id": query.tenant_id}},
                                        {"terms": {"knowledge_base_id": query.knowledge_base_ids}},
                                    ]
                                }
                            },
                        }
                    }
                },
            },
        )
        hits = response.json().get("hits", {}).get("hits", [])
        return [VectorHit(str(item["_id"]), float(item["_score"])) for item in hits]

    async def delete_version(
        self, session: AsyncSession, spec: VectorIndexSpec, document_version_id: str
    ) -> None:
        del session
        await self._request(
            "POST",
            f"/{spec.collection_name}/_delete_by_query?refresh=true",
            json={"query": {"term": {"document_version_id": document_version_id}}},
        )

    async def health(self, session: AsyncSession) -> VectorStoreHealth:
        del session
        try:
            response = await self._request("GET", "/_cluster/health")
        except Exception as exc:
            return VectorStoreHealth(False, str(exc))
        status = str(response.json().get("status", "unknown"))
        return VectorStoreHealth(status != "red", f"OpenSearch cluster status: {status}")


def _int_value(value: object, default: int) -> int:
    return int(value) if isinstance(value, (int, float, str)) else default
