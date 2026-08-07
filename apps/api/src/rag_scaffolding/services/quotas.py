from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache
from typing import cast

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.core.config import Settings
from rag_scaffolding.models.entities import (
    Document,
    DocumentVersion,
    KnowledgeBase,
    Membership,
    RagApp,
    Tenant,
)


@dataclass(frozen=True)
class QuotaExceeded(Exception):
    quota: str
    limit: int
    used: int
    requested: int = 1
    retry_after: int | None = None

    @property
    def message(self) -> str:
        return f"Tenant quota exceeded: {self.quota} ({self.used}/{self.limit})"

    def __str__(self) -> str:
        return self.message


class QuotaBackendUnavailable(RuntimeError):
    pass


def quota_limits(settings: Settings) -> dict[str, int]:
    return {
        "members": settings.quota_members,
        "knowledge_bases": settings.quota_knowledge_bases,
        "documents": settings.quota_documents,
        "rag_apps": settings.quota_rag_apps,
        "storage_bytes": settings.quota_storage_bytes,
        "chat_requests_per_minute": settings.quota_chat_requests_per_minute,
    }


async def lock_tenant(session: AsyncSession, tenant_id: str) -> None:
    tenant = await session.scalar(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update())
    if tenant is None:
        raise ValueError("Tenant not found")


async def resource_usage(session: AsyncSession, tenant_id: str, resource: str) -> int:
    if resource == "storage_bytes":
        value = await session.scalar(
            select(func.coalesce(func.sum(DocumentVersion.size_bytes), 0))
            .select_from(DocumentVersion)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(
                DocumentVersion.tenant_id == tenant_id,
                Document.tenant_id == tenant_id,
            )
        )
        return int(value or 0)

    if resource == "members":
        value = await session.scalar(
            select(func.count(Membership.id)).where(Membership.tenant_id == tenant_id)
        )
    elif resource == "knowledge_bases":
        value = await session.scalar(
            select(func.count(KnowledgeBase.id)).where(
                KnowledgeBase.tenant_id == tenant_id,
                KnowledgeBase.status == "active",
            )
        )
    elif resource == "documents":
        value = await session.scalar(
            select(func.count(Document.id)).where(
                Document.tenant_id == tenant_id,
                Document.deleted_at.is_(None),
            )
        )
    elif resource == "rag_apps":
        value = await session.scalar(
            select(func.count(RagApp.id)).where(RagApp.tenant_id == tenant_id)
        )
    else:
        raise ValueError(f"Unknown quota resource: {resource}")
    return int(value or 0)


async def tenant_usage(session: AsyncSession, tenant_id: str) -> dict[str, int]:
    resources = ("members", "knowledge_bases", "documents", "rag_apps", "storage_bytes")
    return {resource: await resource_usage(session, tenant_id, resource) for resource in resources}


async def enforce_resource_quotas(
    session: AsyncSession,
    *,
    tenant_id: str,
    settings: Settings,
    increments: dict[str, int],
) -> None:
    await lock_tenant(session, tenant_id)
    limits = quota_limits(settings)
    for resource, requested in increments.items():
        if requested <= 0:
            continue
        limit = limits[resource]
        if limit == 0:
            continue
        used = await resource_usage(session, tenant_id, resource)
        if used + requested > limit:
            raise QuotaExceeded(resource, limit, used, requested)


@lru_cache
def _redis_client(url: str) -> Redis:
    return cast(Redis, Redis.from_url(url, decode_responses=True))


async def enforce_chat_rate_limit(
    settings: Settings,
    *,
    tenant_id: str,
    now: float | None = None,
) -> None:
    limit = settings.quota_chat_requests_per_minute
    if limit == 0 or settings.env == "test":
        return
    current = now if now is not None else time.time()
    window = int(current // 60)
    retry_after = max(1, 60 - int(current % 60))
    key = f"rag:quota:chat:{tenant_id}:{window}"
    try:
        pipeline = _redis_client(settings.redis_url).pipeline(transaction=True)
        pipeline.incr(key)
        pipeline.expire(key, 61)
        result = await pipeline.execute()
        used = int(result[0])
    except RedisError as exc:
        if settings.env == "production":
            raise QuotaBackendUnavailable("Rate limit backend is unavailable") from exc
        return
    if used > limit:
        raise QuotaExceeded(
            "chat_requests_per_minute",
            limit,
            used,
            retry_after=retry_after,
        )
