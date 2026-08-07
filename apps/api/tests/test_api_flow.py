import json

from httpx import AsyncClient
from pytest import MonkeyPatch
from sqlalchemy import select

import rag_scaffolding.api.routes.documents as document_routes
import rag_scaffolding.services.chat as chat_service
import rag_scaffolding.services.cleanup as cleanup_service
from rag_scaffolding.db.session import SessionLocal
from rag_scaffolding.models.entities import (
    Chunk,
    Citation,
    Conversation,
    Document,
    DocumentVersion,
    JobStatus,
    Message,
    MessageRole,
    OutboxEvent,
)
from rag_scaffolding.services.cleanup import cleanup_deleted_document
from rag_scaffolding.services.providers import hash_embedding
from rag_scaffolding.services.text import search_tokens


async def test_bootstrap_resources_retrieval_and_citations(
    client: AsyncClient, monkeypatch: MonkeyPatch
) -> None:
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

    usage = await client.get("/api/v1/usage")
    assert usage.status_code == 200
    assert usage.json()["usage"] == {
        "members": 1,
        "knowledge_bases": 0,
        "documents": 0,
        "rag_apps": 0,
        "storage_bytes": 0,
    }
    assert usage.json()["limits"]["chat_requests_per_minute"] > 0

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

    provider_response = await client.post(
        "/api/v1/providers",
        json={
            "name": "Streaming chat",
            "provider_type": "openai_compatible",
            "base_url": "https://models.example.com/v1",
            "capabilities": ["chat"],
        },
    )
    assert provider_response.status_code == 201, provider_response.text
    streaming_app_response = await client.post(
        "/api/v1/rag-apps",
        json={
            "name": "Streaming Assistant",
            "slug": "streaming-assistant",
            "knowledge_base_ids": [knowledge_base["id"]],
            "chat_provider_id": provider_response.json()["id"],
            "chat_model": "chat-model",
        },
    )
    assert streaming_app_response.status_code == 201, streaming_app_response.text
    streaming_app = streaming_app_response.json()

    class StreamingProvider:
        def __init__(self) -> None:
            self.calls: list[list[dict[str, str]]] = []

        async def stream(self, *, model: str, messages: list[dict[str, str]]):  # type: ignore[no-untyped-def]
            assert model == "chat-model"
            self.calls.append(messages)
            for content in ["真实", "流式"]:
                yield content

    streaming_provider = StreamingProvider()
    monkeypatch.setattr(chat_service, "chat_provider", lambda _: streaming_provider)
    first_stream = await client.post(
        "/api/v1/chat",
        json={"app_id": streaming_app["id"], "message": "第一轮问题"},
    )
    assert first_stream.status_code == 200
    first_frames = [frame for frame in first_stream.text.split("\n\n") if frame]
    first_tokens = [
        json.loads(next(line[6:] for line in frame.splitlines() if line.startswith("data: ")))[
            "content"
        ]
        for frame in first_frames
        if frame.startswith("event: token")
    ]
    assert first_tokens == ["真实", "流式"]
    first_done_frame = next(frame for frame in first_frames if frame.startswith("event: done"))
    first_done = json.loads(
        next(line[6:] for line in first_done_frame.splitlines() if line.startswith("data: "))
    )
    second_stream = await client.post(
        "/api/v1/chat",
        json={
            "app_id": streaming_app["id"],
            "message": "第二轮问题",
            "conversation_id": first_done["conversation_id"],
        },
    )
    assert second_stream.status_code == 200
    assert "event: done" in second_stream.text
    second_messages = streaming_provider.calls[-1]
    assert {"role": "user", "content": "第一轮问题"} in second_messages
    assert {"role": "assistant", "content": "真实流式"} in second_messages
    assert second_messages[-1]["content"].endswith("Question: 第二轮问题")
    published_streaming_app = await client.post(
        f"/api/v1/rag-apps/{streaming_app['id']}/publish",
        json={"published": True},
    )
    assert published_streaming_app.status_code == 200
    compatible_stream = await client.post(
        "/v1/chat/completions",
        json={
            "model": streaming_app["slug"],
            "stream": True,
            "messages": [
                {"role": "user", "content": "之前的问题"},
                {"role": "assistant", "content": "之前的回答"},
                {"role": "user", "content": "现在的问题"},
            ],
        },
    )
    assert compatible_stream.status_code == 200
    assert '"content": "真实"' in compatible_stream.text
    assert "data: [DONE]" in compatible_stream.text
    compatible_messages = streaming_provider.calls[-1]
    assert {"role": "user", "content": "之前的问题"} in compatible_messages
    assert {"role": "assistant", "content": "之前的回答"} in compatible_messages

    class FailingStreamingProvider:
        async def stream(self, *, model: str, messages: list[dict[str, str]]):  # type: ignore[no-untyped-def]
            del model, messages
            yield "部分回答"
            raise RuntimeError("provider unavailable")

    monkeypatch.setattr(chat_service, "chat_provider", lambda _: FailingStreamingProvider())
    failed_stream = await client.post(
        "/api/v1/chat",
        json={"app_id": streaming_app["id"], "message": "失败问题"},
    )
    assert "event: token" in failed_stream.text
    assert "event: error" in failed_stream.text
    assert "event: done" not in failed_stream.text
    async with SessionLocal() as session:
        failed_conversation = await session.scalar(
            select(Conversation).where(
                Conversation.rag_app_id == streaming_app["id"],
                Conversation.title == "失败问题",
            )
        )
        assert failed_conversation is not None
        failed_roles = list(
            (
                await session.scalars(
                    select(Message.role).where(Message.conversation_id == failed_conversation.id)
                )
            ).all()
        )
        assert failed_roles == [MessageRole.user]

    class MemoryObjectStore:
        def __init__(self) -> None:
            self.objects: dict[str, bytes] = {}

        def put(self, key: str, data: bytes, content_type: str) -> None:
            del content_type
            self.objects[key] = data

        def delete(self, key: str) -> None:
            self.objects.pop(key, None)

    object_store = MemoryObjectStore()
    monkeypatch.setattr(document_routes, "get_object_store", lambda: object_store)
    monkeypatch.setattr(cleanup_service, "get_object_store", lambda: object_store)

    url_job = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents/url",
        json={"url": "https://docs.example.com/guide", "max_pages": 10, "max_depth": 1},
    )
    assert url_job.status_code == 202, url_job.text
    documents = (
        await client.get(f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents")
    ).json()
    url_document = next(item for item in documents if item["source_type"] == "url")
    refreshed = await client.post(
        f"/api/v1/documents/{url_document['id']}/refresh",
        json={"max_pages": 5, "max_depth": 1},
    )
    assert refreshed.status_code == 202, refreshed.text
    url_versions = await client.get(f"/api/v1/documents/{url_document['id']}/versions")
    assert [item["version"] for item in url_versions.json()] == [2, 1]

    new_version = await client.post(
        f"/api/v1/documents/{document.id}/versions/upload",
        files={"file": ("delivery-v2.md", b"updated delivery guide", "text/markdown")},
    )
    assert new_version.status_code == 202, new_version.text
    async with SessionLocal() as session:
        outbox_events = list((await session.scalars(select(OutboxEvent))).all())
    assert any(
        event.task_name == "rag.ingest_document"
        and event.payload.get("args") == [new_version.json()["id"], principal["tenant_id"]]
        for event in outbox_events
    )
    duplicate = await client.post(
        f"/api/v1/documents/{document.id}/versions/upload",
        files={"file": ("delivery-v2.md", b"updated delivery guide", "text/markdown")},
    )
    assert duplicate.status_code == 202
    assert duplicate.json()["id"] == new_version.json()["id"]
    versions = await client.get(f"/api/v1/documents/{document.id}/versions")
    assert versions.status_code == 200
    assert [item["version"] for item in versions.json()] == [2, 1]

    deleted = await client.delete(f"/api/v1/knowledge-bases/{knowledge_base['id']}")
    assert deleted.status_code == 204
    assert knowledge_base["id"] not in {
        item["id"] for item in (await client.get("/api/v1/knowledge-bases")).json()
    }
    blocked_chat = await client.post(
        "/api/v1/chat", json={"app_id": rag_app["id"], "message": "还能检索吗？"}
    )
    assert blocked_chat.status_code == 404

    await cleanup_deleted_document(document.id, principal["tenant_id"])
    async with SessionLocal() as session:
        version_ids = list(
            (
                await session.scalars(
                    select(DocumentVersion.id).where(DocumentVersion.document_id == document.id)
                )
            ).all()
        )
        version_sizes = list(
            (
                await session.scalars(
                    select(DocumentVersion.size_bytes).where(
                        DocumentVersion.document_id == document.id
                    )
                )
            ).all()
        )
        assert all(size == 0 for size in version_sizes)
        assert not (
            await session.scalars(
                select(Chunk.id).where(Chunk.document_version_id.in_(version_ids))
            )
        ).all()
        assert not (
            await session.scalars(
                select(Citation.id).where(Citation.message_id == done_payload["message_id"])
            )
        ).all()
    assert object_store.objects == {}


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
