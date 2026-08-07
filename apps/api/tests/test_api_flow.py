import json

from httpx import AsyncClient

from rag_scaffolding.db.session import SessionLocal
from rag_scaffolding.models.entities import Chunk, Document, DocumentVersion, JobStatus
from rag_scaffolding.services.providers import hash_embedding
from rag_scaffolding.services.text import search_tokens


async def test_bootstrap_resources_retrieval_and_citations(client: AsyncClient) -> None:
    status = await client.get("/api/v1/auth/status")
    assert status.json() == {"initialized": False}

    response = await client.post(
        "/api/v1/auth/bootstrap",
        json={
            "tenant_name": "Example Corp",
            "tenant_slug": "example-corp",
            "email": "owner@example.com",
            "display_name": "Owner",
            "password": "correct-horse-battery-staple",
        },
    )
    assert response.status_code == 201, response.text
    principal = response.json()
    assert principal["role"] == "owner"

    backend_response = await client.post(
        "/api/v1/vector-backends",
        json={"name": "Local vectors", "backend_type": "pgvector"},
    )
    assert backend_response.status_code == 201, backend_response.text
    backend = backend_response.json()
    assert backend["capabilities"]["metadata_filtering"] is True
    health = await client.get(f"/api/v1/vector-backends/{backend['id']}/health")
    assert health.json()["ok"] is True

    profile_response = await client.post(
        "/api/v1/providers/embedding-profiles",
        json={
            "name": "Local 384d",
            "vector_backend_id": backend["id"],
            "model": "local-hash-development",
            "dimensions": 384,
            "index_config": {"m": 16, "ef_construction": 64},
        },
    )
    assert profile_response.status_code == 201, profile_response.text
    assert profile_response.json()["vector_backend_id"] == backend["id"]

    knowledge_response = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": "Delivery Guide", "description": "Internal delivery knowledge"},
    )
    assert knowledge_response.status_code == 201, knowledge_response.text
    knowledge_base = knowledge_response.json()

    app_response = await client.post(
        "/api/v1/rag-apps",
        json={
            "name": "Delivery Assistant",
            "slug": "delivery-assistant",
            "knowledge_base_ids": [knowledge_base["id"]],
        },
    )
    assert app_response.status_code == 201, app_response.text
    rag_app = app_response.json()
    published = await client.post(
        f"/api/v1/rag-apps/{rag_app['id']}/publish", json={"published": True}
    )
    assert published.json()["published"] is True

    async with SessionLocal() as session:
        document = Document(
            tenant_id=principal["tenant_id"],
            knowledge_base_id=knowledge_base["id"],
            name="delivery.md",
            source_type="upload",
        )
        session.add(document)
        await session.flush()
        version = DocumentVersion(
            tenant_id=principal["tenant_id"],
            document_id=document.id,
            version=1,
            sha256="a" * 64,
            status=JobStatus.ready,
            raw_text="交付验收必须经过安全检查。",
        )
        session.add(version)
        await session.flush()
        document.active_version_id = version.id
        content = "交付验收必须经过安全检查，并记录审批结果。"
        session.add(
            Chunk(
                tenant_id=principal["tenant_id"],
                knowledge_base_id=knowledge_base["id"],
                document_version_id=version.id,
                ordinal=0,
                content=content,
                parent_content=content,
                token_count=20,
                search_tokens=search_tokens(content),
                embedding=hash_embedding(content, 384),
            )
        )
        await session.commit()

    chunk_preview = await client.get(f"/api/v1/documents/{document.id}/chunks")
    assert chunk_preview.status_code == 200, chunk_preview.text
    preview_payload = chunk_preview.json()
    assert preview_payload["total"] == 1
    assert preview_payload["items"][0]["ordinal"] == 0
    assert preview_payload["items"][0]["content"] == content

    chat = await client.post(
        "/api/v1/chat", json={"app_id": rag_app["id"], "message": "交付验收需要什么？"}
    )
    assert chat.status_code == 200, chat.text
    frames = [frame for frame in chat.text.split("\n\n") if frame]
    retrieval = next(frame for frame in frames if frame.startswith("event: retrieval"))
    citations = json.loads(
        next(line[6:] for line in retrieval.splitlines() if line.startswith("data: "))
    )["citations"]
    assert citations[0]["document_name"] == "delivery.md"
    done = next(frame for frame in frames if frame.startswith("event: done"))
    done_payload = json.loads(
        next(line[6:] for line in done.splitlines() if line.startswith("data: "))
    )

    citation_response = await client.get(f"/api/v1/messages/{done_payload['message_id']}/citations")
    assert citation_response.status_code == 200
    assert citation_response.json()[0]["quote"].startswith("交付验收")

    compatible = await client.post(
        "/v1/chat/completions",
        json={
            "model": "delivery-assistant",
            "messages": [{"role": "user", "content": "安全检查是什么？"}],
        },
    )
    assert compatible.status_code == 200, compatible.text
    assert compatible.json()["object"] == "chat.completion"


async def test_bootstrap_cannot_run_twice(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/bootstrap",
        json={
            "tenant_name": "Other",
            "tenant_slug": "other-tenant",
            "email": "other@example.com",
            "display_name": "Other",
            "password": "another-long-password",
        },
    )
    assert response.status_code == 409


async def test_tenant_control_plane_and_knowledge_grants(client: AsyncClient) -> None:
    owner_login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "owner@example.com",
            "password": "correct-horse-battery-staple",
        },
    )
    assert owner_login.status_code == 200
    owner = owner_login.json()

    created_tenant = await client.post(
        "/api/v1/tenants",
        json={"name": "Second Workspace", "slug": "second-workspace"},
    )
    assert created_tenant.status_code == 201
    assert created_tenant.json()["role"] == "owner"
    switched = await client.post(f"/api/v1/auth/switch/{owner['tenant_id']}")
    assert switched.status_code == 200

    invited = await client.post(
        "/api/v1/members",
        json={
            "email": "viewer@example.com",
            "display_name": "Viewer",
            "role": "viewer",
            "temporary_password": "viewer-correct-horse",
        },
    )
    assert invited.status_code == 201, invited.text
    viewer_id = invited.json()["user_id"]
    knowledge = await client.post("/api/v1/knowledge-bases", json={"name": "Restricted KB"})
    assert knowledge.status_code == 201
    knowledge_id = knowledge.json()["id"]
    grant = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_id}/grants",
        json={"user_id": viewer_id, "permission": "read"},
    )
    assert grant.status_code == 201

    viewer_login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "viewer@example.com",
            "password": "viewer-correct-horse",
        },
    )
    assert viewer_login.status_code == 200
    viewer_kbs = await client.get("/api/v1/knowledge-bases")
    assert viewer_kbs.status_code == 200
    assert [item["id"] for item in viewer_kbs.json()] == [knowledge_id]
    assert (await client.get("/api/v1/auth/api-keys")).status_code == 403

    owner_login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "owner@example.com",
            "password": "correct-horse-battery-staple",
        },
    )
    assert owner_login.status_code == 200
    removed = await client.delete(f"/api/v1/members/{viewer_id}")
    assert removed.status_code == 204
    assert (await client.get(f"/api/v1/knowledge-bases/{knowledge_id}/grants")).status_code == 200
    assert (await client.get(f"/api/v1/knowledge-bases/{knowledge_id}/grants")).json() == []
