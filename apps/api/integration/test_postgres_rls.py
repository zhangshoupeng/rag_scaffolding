from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from rag_scaffolding.db.session import SessionLocal, set_tenant_context
from rag_scaffolding.models.entities import ApiKey, KnowledgeBase, OutboxEvent, Tenant, User
from rag_scaffolding.services.outbox import enqueue_task

pytestmark = pytest.mark.asyncio


async def test_runtime_role_enforces_rls_and_supports_control_plane_lookups() -> None:
    suffix = uuid.uuid4().hex[:10]
    async with SessionLocal() as session:
        first = Tenant(name="RLS First", slug=f"rls-first-{suffix}")
        second = Tenant(name="RLS Second", slug=f"rls-second-{suffix}")
        session.add_all([first, second])
        await session.commit()

        await set_tenant_context(session, first.id)
        first_kb = KnowledgeBase(tenant_id=first.id, name="First knowledge")
        session.add(first_kb)
        enqueue_task(
            session,
            tenant_id=first.id,
            task_name="rag.cleanup_document",
            args=["first-document", first.id],
        )
        await session.commit()

        await set_tenant_context(session, second.id)
        second_kb = KnowledgeBase(tenant_id=second.id, name="Second knowledge")
        session.add(second_kb)
        api_key = ApiKey(
            tenant_id=second.id,
            user_id=str(uuid.uuid4()),
            name="integration",
            key_prefix="rag_test",
            key_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            scopes=["chat:write"],
        )
        api_user = User(
            id=api_key.user_id,
            email=f"rls-{suffix}@example.com",
            display_name="RLS User",
            password_hash=None,
        )
        session.add_all([second_kb, api_user])
        await session.flush()
        session.add(api_key)
        enqueue_task(
            session,
            tenant_id=second.id,
            task_name="rag.cleanup_document",
            args=["second-document", second.id],
        )
        await session.commit()
        api_key_hash = api_key.key_hash

    async with SessionLocal() as first_session:
        await set_tenant_context(first_session, first.id)
        visible = list((await first_session.scalars(select(KnowledgeBase))).all())
        assert [item.id for item in visible] == [first_kb.id]
        assert await first_session.get(KnowledgeBase, second_kb.id) is None

    async with SessionLocal() as forbidden_session:
        await set_tenant_context(forbidden_session, first.id)
        forbidden_session.add(KnowledgeBase(tenant_id=second.id, name="Cross-tenant write"))
        with pytest.raises(DBAPIError):
            await forbidden_session.commit()
        await forbidden_session.rollback()

    async with SessionLocal() as control_session:
        resolved_key = await control_session.scalar(
            select(ApiKey).where(ApiKey.key_hash == api_key_hash)
        )
        assert resolved_key is not None
        events = list((await control_session.scalars(select(OutboxEvent))).all())
        event_tenants = {event.tenant_id for event in events}
        assert {first.id, second.id}.issubset(event_tenants)
