import json
from typing import cast

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.services.vector_stores.base import (
    VectorIndexSpec,
    VectorQuery,
    VectorRecord,
)
from rag_scaffolding.services.vector_stores.milvus import MilvusVectorStore
from rag_scaffolding.services.vector_stores.opensearch import OpenSearchVectorStore
from rag_scaffolding.services.vector_stores.qdrant import QdrantVectorStore

SESSION = cast(AsyncSession, None)
SPEC = VectorIndexSpec(
    tenant_id="tenant-1",
    profile_id="profile-1",
    dimensions=3,
    collection_name="rag_profile1",
    index_config={"m": 12, "ef_construction": 80},
)
RECORD = VectorRecord(
    chunk_id="chunk-1",
    vector=[1.0, 0.0, 0.0],
    tenant_id="tenant-1",
    knowledge_base_id="kb-1",
    document_version_id="version-1",
)
QUERY = VectorQuery(
    vector=[1.0, 0.0, 0.0],
    tenant_id="tenant-1",
    knowledge_base_ids=["kb-1"],
    limit=5,
)


async def test_qdrant_collection_upsert_filter_and_delete_contract() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(404)
        if request.url.path.endswith("/points/query"):
            return httpx.Response(
                200, json={"result": {"points": [{"id": "chunk-1", "score": 0.9}]}}
            )
        return httpx.Response(200, json={"result": {}})

    store = QdrantVectorStore(
        endpoint="http://qdrant",
        api_key="secret",
        config={"auth_type": "api-key"},
        transport=httpx.MockTransport(handler),
    )
    await store.ensure_index(SESSION, SPEC)
    await store.upsert(SESSION, SPEC, [RECORD])
    hits = await store.search(SESSION, SPEC, QUERY)
    await store.delete_version(SESSION, SPEC, "version-1")

    create = _json_request(requests[1])
    assert create["vectors"] == {"size": 3, "distance": "Cosine"}
    assert [_json_request(request)["field_name"] for request in requests[2:5]] == [
        "tenant_id",
        "knowledge_base_id",
        "document_version_id",
    ]
    upsert = _json_request(requests[5])
    assert upsert["points"][0]["payload"]["tenant_id"] == "tenant-1"
    query = _json_request(requests[6])
    assert query["filter"]["must"][1]["match"]["any"] == ["kb-1"]
    assert requests[0].headers["api-key"] == "secret"
    assert hits[0].chunk_id == "chunk-1"
    assert _json_request(requests[7])["filter"]["must"][0]["match"]["value"] == "version-1"


async def test_opensearch_mapping_bulk_and_filtered_knn_contract() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "HEAD":
            return httpx.Response(404)
        if request.url.path.endswith("/_search"):
            return httpx.Response(200, json={"hits": {"hits": [{"_id": "chunk-1", "_score": 1.4}]}})
        if request.url.path == "/_bulk":
            return httpx.Response(200, json={"errors": False})
        return httpx.Response(200, json={})

    store = OpenSearchVectorStore(
        endpoint="http://opensearch",
        api_key=None,
        config={},
        transport=httpx.MockTransport(handler),
    )
    await store.ensure_index(SESSION, SPEC)
    await store.upsert(SESSION, SPEC, [RECORD])
    hits = await store.search(SESSION, SPEC, QUERY)
    await store.delete_version(SESSION, SPEC, "version-1")

    mapping = _json_request(requests[1])
    assert mapping["mappings"]["properties"]["embedding"]["dimension"] == 3
    bulk_lines = requests[2].content.decode().splitlines()
    assert json.loads(bulk_lines[0])["index"]["_id"] == "chunk-1"
    search = _json_request(requests[3])
    filters = search["query"]["knn"]["embedding"]["filter"]["bool"]["filter"]
    assert {"term": {"tenant_id": "tenant-1"}} in filters
    assert hits[0].score == 1.4


async def test_milvus_schema_upsert_filter_and_delete_contract() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/collections/describe"):
            return httpx.Response(200, json={"code": 100, "message": "not found"})
        if request.url.path.endswith("/entities/search"):
            return httpx.Response(
                200, json={"code": 0, "data": [{"id": "chunk-1", "distance": 0.8}]}
            )
        return httpx.Response(200, json={"code": 0, "data": {}})

    store = MilvusVectorStore(
        endpoint="http://milvus",
        api_key="token",
        config={},
        transport=httpx.MockTransport(handler),
    )
    await store.ensure_index(SESSION, SPEC)
    await store.upsert(SESSION, SPEC, [RECORD])
    hits = await store.search(SESSION, SPEC, QUERY)
    await store.delete_version(SESSION, SPEC, "version-1")

    schema = _json_request(requests[1])
    vector_field = schema["schema"]["fields"][1]
    assert vector_field["elementTypeParams"]["dim"] == "3"
    assert schema["indexParams"][0]["indexType"] == "HNSW"
    assert schema["indexParams"][1]["indexType"] == "INVERTED"
    assert _json_request(requests[2])["data"][0]["knowledge_base_id"] == "kb-1"
    assert 'knowledge_base_id in ["kb-1"]' in _json_request(requests[3])["filter"]
    assert hits[0].chunk_id == "chunk-1"
    assert _json_request(requests[4])["filter"] == 'document_version_id == "version-1"'


def _json_request(request: httpx.Request) -> dict[str, object]:
    return cast(dict[str, object], json.loads(request.content))
