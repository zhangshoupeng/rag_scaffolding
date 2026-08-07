import json
from collections.abc import Sequence
from typing import Any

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


class MilvusVectorStore(HttpVectorStore, VectorStore):
    backend_type = VectorBackendType.milvus
    capabilities = VectorStoreCapabilities(metadata_filtering=True)

    async def ensure_index(self, session: AsyncSession, spec: VectorIndexSpec) -> None:
        del session
        response = await self._milvus_request(
            "/v2/vectordb/collections/describe",
            {"collectionName": spec.collection_name},
            allow_missing=True,
        )
        if _milvus_code(response) == 0:
            return
        index_type = str(spec.index_config.get("index_type", "HNSW"))
        index_params: dict[str, object] = {}
        if index_type == "HNSW":
            index_params.update(
                {
                    "M": _int_value(spec.index_config.get("m"), 16),
                    "efConstruction": _int_value(spec.index_config.get("ef_construction"), 128),
                }
            )
        await self._milvus_request(
            "/v2/vectordb/collections/create",
            {
                "collectionName": spec.collection_name,
                "schema": {
                    "autoId": False,
                    "enabledDynamicField": False,
                    "fields": [
                        {
                            "fieldName": "id",
                            "dataType": "VarChar",
                            "isPrimary": True,
                            "elementTypeParams": {"max_length": 64},
                        },
                        {
                            "fieldName": "vector",
                            "dataType": "FloatVector",
                            "elementTypeParams": {"dim": str(spec.dimensions)},
                        },
                        {
                            "fieldName": "tenant_id",
                            "dataType": "VarChar",
                            "elementTypeParams": {"max_length": 64},
                        },
                        {
                            "fieldName": "knowledge_base_id",
                            "dataType": "VarChar",
                            "elementTypeParams": {"max_length": 64},
                        },
                        {
                            "fieldName": "document_version_id",
                            "dataType": "VarChar",
                            "elementTypeParams": {"max_length": 64},
                        },
                    ],
                },
                "indexParams": [
                    {
                        "fieldName": "vector",
                        "indexName": "vector_index",
                        "metricType": spec.metric.upper(),
                        "indexType": index_type,
                        "params": index_params,
                    },
                    *[
                        {
                            "fieldName": field_name,
                            "indexName": f"{field_name}_index",
                            "indexType": "INVERTED",
                        }
                        for field_name in (
                            "tenant_id",
                            "knowledge_base_id",
                            "document_version_id",
                        )
                    ],
                ],
            },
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
        await self._milvus_request(
            "/v2/vectordb/entities/upsert",
            {
                "collectionName": spec.collection_name,
                "data": [
                    {
                        "id": record.chunk_id,
                        "vector": record.vector,
                        "tenant_id": record.tenant_id,
                        "knowledge_base_id": record.knowledge_base_id,
                        "document_version_id": record.document_version_id,
                    }
                    for record in records
                ],
            },
        )

    async def search(
        self, session: AsyncSession, spec: VectorIndexSpec, query: VectorQuery
    ) -> list[VectorHit]:
        del session
        response = await self._milvus_request(
            "/v2/vectordb/entities/search",
            {
                "collectionName": spec.collection_name,
                "data": [query.vector],
                "annsField": "vector",
                "limit": query.limit,
                "filter": (
                    f"tenant_id == {_literal(query.tenant_id)} and "
                    f"knowledge_base_id in {_literal(query.knowledge_base_ids)}"
                ),
                "outputFields": ["id"],
                "searchParams": {"metricType": spec.metric.upper()},
            },
        )
        data = response.get("data", [])
        if data and isinstance(data[0], list):
            data = data[0]
        return [
            VectorHit(
                str(item.get("id", item.get("entity", {}).get("id"))), float(item["distance"])
            )
            for item in data
        ]

    async def delete_version(
        self, session: AsyncSession, spec: VectorIndexSpec, document_version_id: str
    ) -> None:
        del session
        await self._milvus_request(
            "/v2/vectordb/entities/delete",
            {
                "collectionName": spec.collection_name,
                "filter": f"document_version_id == {_literal(document_version_id)}",
            },
        )

    async def health(self, session: AsyncSession) -> VectorStoreHealth:
        del session
        try:
            await self._milvus_request("/v2/vectordb/collections/list", {})
        except Exception as exc:
            return VectorStoreHealth(False, str(exc))
        return VectorStoreHealth(True, "Milvus is ready")

    async def _milvus_request(
        self, path: str, payload: dict[str, object], *, allow_missing: bool = False
    ) -> dict[str, Any]:
        response = await self._request("POST", path, json=payload)
        body: dict[str, Any] = response.json()
        code = _milvus_code(body)
        if code and not allow_missing:
            detail = body.get("message", body.get("data", "unknown error"))
            raise VectorStoreError(f"Milvus returned code {code}: {detail}")
        return body


def _milvus_code(payload: dict[str, Any]) -> int:
    value = payload.get("code", 0)
    return int(value) if isinstance(value, (int, str)) else -1


def _literal(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def _int_value(value: object, default: int) -> int:
    return int(value) if isinstance(value, (int, float, str)) else default
