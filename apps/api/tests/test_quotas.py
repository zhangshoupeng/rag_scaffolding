from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Self

import pytest
from pytest import MonkeyPatch
from sqlalchemy import select

import rag_scaffolding.services.quotas as quota_service
from rag_scaffolding.core.config import Settings
from rag_scaffolding.db.session import SessionLocal
from rag_scaffolding.models.entities import (
    Document,
    DocumentVersion,
    KnowledgeBase,
    Membership,
    Tenant,
    TenantRole,
    User,
)
from rag_scaffolding.services.quotas import (
    QuotaExceeded,
    enforce_chat_rate_limit,
    enforce_resource_quotas,
    tenant_usage,
)


async def test_resource_quotas_count_tenant_rows_and_source_bytes() -> None:
    suffix = uuid.uuid4().hex[:10]
    async with SessionLocal() as session:
        tenant = Tenant(name="Quota tenant", slug=f"quota-{suffix}")
        session.add(tenant)
        await session.flush()
        user = User(
            email=f"quota-{suffix}@example.com",
            display_name="Quota owner",
            password_hash=None,
        )
        knowledge_base = KnowledgeBase(tenant_id=tenant.id, name="Quota knowledge")
        session.add_all([user, knowledge_base])
        await session.flush()
        membership = Membership(
            tenant_id=tenant.id,
            user_id=user.id,
            role=TenantRole.owner,
        )
        document = Document(
            tenant_id=tenant.id,
            knowledge_base_id=knowledge_base.id,
            name="quota.md",
        )
        session.add_all([membership, document])
        await session.flush()
        session.add(
            DocumentVersion(
                tenant_id=tenant.id,
                document_id=document.id,
                version=1,
                sha256="b" * 64,
                size_bytes=512,
            )
        )
        await session.commit()

        usage = await tenant_usage(session, tenant.id)
        assert usage["members"] == 1
        assert usage["documents"] == 1
        assert usage["storage_bytes"] == 512

        document.deleted_at = datetime.now(UTC)
        await session.commit()
        usage = await tenant_usage(session, tenant.id)
        assert usage["documents"] == 0
        assert usage["storage_bytes"] == 512

        version = await session.scalar(
            select(DocumentVersion).where(DocumentVersion.document_id == document.id)
        )
        assert version is not None
        version.size_bytes = 0
        await session.commit()
        assert (await tenant_usage(session, tenant.id))["storage_bytes"] == 0

        document.deleted_at = None
        version.size_bytes = 512
        await session.commit()

        settings = Settings(quota_members=1, quota_storage_bytes=600)
        with pytest.raises(QuotaExceeded, match="members"):
            await enforce_resource_quotas(
                session,
                tenant_id=tenant.id,
                settings=settings,
                increments={"members": 1},
            )
        with pytest.raises(QuotaExceeded, match="storage_bytes"):
            await enforce_resource_quotas(
                session,
                tenant_id=tenant.id,
                settings=settings,
                increments={"storage_bytes": 100},
            )


async def test_chat_rate_limit_uses_shared_fixed_window(monkeypatch: MonkeyPatch) -> None:
    class FakePipeline:
        count = 0

        def incr(self, _: str) -> Self:
            return self

        def expire(self, _: str, __: int) -> Self:
            return self

        async def execute(self) -> list[int]:
            type(self).count += 1
            return [type(self).count, 1]

    class FakeRedis:
        def pipeline(self, *, transaction: bool) -> FakePipeline:
            assert transaction is True
            return FakePipeline()

    monkeypatch.setattr(quota_service, "_redis_client", lambda _: FakeRedis())
    settings = Settings(env="development", quota_chat_requests_per_minute=2)

    await enforce_chat_rate_limit(settings, tenant_id="tenant-a", now=120.0)
    await enforce_chat_rate_limit(settings, tenant_id="tenant-a", now=120.0)
    with pytest.raises(QuotaExceeded) as caught:
        await enforce_chat_rate_limit(settings, tenant_id="tenant-a", now=120.0)
    assert caught.value.quota == "chat_requests_per_minute"
    assert caught.value.retry_after == 60
