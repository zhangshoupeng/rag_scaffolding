from dataclasses import dataclass
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.models.entities import (
    Chunk,
    Document,
    EmbeddingProfile,
    KnowledgeBase,
    ProviderConfig,
    RagApp,
)
from rag_scaffolding.services.lexical_store import LexicalHit, PostgresLexicalStore
from rag_scaffolding.services.providers import (
    embedding_provider,
    rerank_provider,
)
from rag_scaffolding.services.vector_stores import VectorHit, VectorQuery
from rag_scaffolding.services.vector_stores.registry import resolve_vector_store


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    document_id: str
    document_name: str
    content: str
    parent_content: str | None
    page_number: int | None
    section: str | None
    score: float
    dense_score: float | None = None
    lexical_score: float | None = None


async def retrieve(
    session: AsyncSession,
    *,
    tenant_id: str,
    app: RagApp,
    query: str,
) -> list[RetrievedChunk]:
    active_knowledge_base_ids = set(
        (
            await session.scalars(
                select(KnowledgeBase.id).where(
                    KnowledgeBase.id.in_(app.knowledge_base_ids),
                    KnowledgeBase.tenant_id == tenant_id,
                    KnowledgeBase.status == "active",
                )
            )
        ).all()
    )
    if active_knowledge_base_ids != set(app.knowledge_base_ids):
        return []

    config = app.retrieval_config
    dense_top_k = _int_config(config, "dense_top_k", 50)
    lexical_top_k = _int_config(config, "lexical_top_k", 50)
    rerank_top_k = _int_config(config, "rerank_top_k", 30)
    final_top_k = _int_config(config, "final_top_k", 8)
    minimum_score = _float_config(config, "minimum_score", 0.05)

    profile = await _embedding_profile(session, tenant_id, app)
    provider_config = (
        await session.get(ProviderConfig, profile.provider_id)
        if profile and profile.provider_id
        else None
    )
    dimension = profile.dimensions if profile else 384
    model = profile.model if profile else "local-hash-development"
    vector = (
        await embedding_provider(provider_config).embed(
            model=model, texts=[query], dimensions=dimension
        )
    )[0]

    binding = await resolve_vector_store(session, tenant_id=tenant_id, profile=profile)
    dense_hits = await binding.store.search(
        session,
        binding.spec,
        VectorQuery(
            vector=vector,
            tenant_id=tenant_id,
            knowledge_base_ids=app.knowledge_base_ids,
            limit=max(dense_top_k, dense_top_k * 2),
        ),
    )
    lexical_hits = await PostgresLexicalStore().search(
        session,
        tenant_id=tenant_id,
        knowledge_base_ids=app.knowledge_base_ids,
        query=query,
        limit=lexical_top_k,
    )
    dense = (
        await _hydrate_hits(
            session,
            tenant_id=tenant_id,
            knowledge_base_ids=app.knowledge_base_ids,
            hits=dense_hits,
            dense=True,
        )
    )[:dense_top_k]
    lexical = await _hydrate_hits(
        session,
        tenant_id=tenant_id,
        knowledge_base_ids=app.knowledge_base_ids,
        hits=lexical_hits,
        dense=False,
    )

    combined = _rrf(dense, lexical)
    candidates = combined[:rerank_top_k]
    if app.rerank_provider_id and app.rerank_model and candidates:
        provider_config = await session.scalar(
            select(ProviderConfig).where(
                ProviderConfig.id == app.rerank_provider_id,
                ProviderConfig.tenant_id == tenant_id,
            )
        )
        if provider_config:
            try:
                ranks = await rerank_provider(provider_config).rerank(
                    model=app.rerank_model,
                    query=query,
                    documents=[item.content for item in candidates],
                    top_n=min(final_top_k, len(candidates)),
                )
                reranked = [
                    _replace_score(candidates[index], score)
                    for index, score in ranks
                    if 0 <= index < len(candidates)
                ]
                return [item for item in reranked if item.score >= minimum_score][:final_top_k]
            except Exception:
                # Retrieval remains available if the optional reranker is unhealthy.
                pass
    return candidates[:final_top_k]


async def _embedding_profile(
    session: AsyncSession, tenant_id: str, app: RagApp
) -> EmbeddingProfile | None:
    if not app.knowledge_base_ids:
        return None
    knowledge_base = await session.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == app.knowledge_base_ids[0],
            KnowledgeBase.tenant_id == tenant_id,
        )
    )
    if not knowledge_base or not knowledge_base.embedding_profile_id:
        return None
    return cast(
        EmbeddingProfile | None,
        await session.scalar(
            select(EmbeddingProfile).where(
                EmbeddingProfile.id == knowledge_base.embedding_profile_id,
                EmbeddingProfile.tenant_id == tenant_id,
            )
        ),
    )


async def _hydrate_hits(
    session: AsyncSession,
    *,
    tenant_id: str,
    knowledge_base_ids: list[str],
    hits: list[VectorHit] | list[LexicalHit],
    dense: bool,
) -> list[RetrievedChunk]:
    if not hits:
        return []
    hit_ids = [item.chunk_id for item in hits]
    scores = {item.chunk_id: item.score for item in hits}
    rows = (
        await session.execute(
            select(Chunk, Document)
            .join(Document, Document.active_version_id == Chunk.document_version_id)
            .join(KnowledgeBase, KnowledgeBase.id == Chunk.knowledge_base_id)
            .where(
                Chunk.id.in_(hit_ids),
                Chunk.tenant_id == tenant_id,
                Chunk.knowledge_base_id.in_(knowledge_base_ids),
                Document.tenant_id == tenant_id,
                Document.deleted_at.is_(None),
                KnowledgeBase.tenant_id == tenant_id,
                KnowledgeBase.status == "active",
            )
        )
    ).all()
    by_id = {
        chunk.id: _from_row(chunk, document, scores[chunk.id], dense=dense)
        for chunk, document in rows
    }
    return [by_id[chunk_id] for chunk_id in hit_ids if chunk_id in by_id]


def _from_row(chunk: Chunk, document: Document, score: float, *, dense: bool) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk.id,
        document_id=document.id,
        document_name=document.name,
        content=chunk.content,
        parent_content=chunk.parent_content,
        page_number=chunk.page_number,
        section=chunk.section,
        score=score,
        dense_score=score if dense else None,
        lexical_score=None if dense else score,
    )


def _rrf(
    dense: list[RetrievedChunk], lexical: list[RetrievedChunk], k: int = 60
) -> list[RetrievedChunk]:
    by_id: dict[str, RetrievedChunk] = {}
    scores: dict[str, float] = {}
    dense_scores = {item.chunk_id: item.score for item in dense}
    lexical_scores = {item.chunk_id: item.score for item in lexical}
    for ranking in (dense, lexical):
        for rank, item in enumerate(ranking, start=1):
            by_id[item.chunk_id] = item
            scores[item.chunk_id] = scores.get(item.chunk_id, 0) + 1 / (k + rank)
    return sorted(
        (
            RetrievedChunk(
                chunk_id=item.chunk_id,
                document_id=item.document_id,
                document_name=item.document_name,
                content=item.content,
                parent_content=item.parent_content,
                page_number=item.page_number,
                section=item.section,
                score=scores[item_id],
                dense_score=dense_scores.get(item_id),
                lexical_score=lexical_scores.get(item_id),
            )
            for item_id, item in by_id.items()
        ),
        key=lambda item: item.score,
        reverse=True,
    )


def _replace_score(item: RetrievedChunk, score: float) -> RetrievedChunk:
    return RetrievedChunk(**{**item.__dict__, "score": score})


def _int_config(config: dict[str, object], key: str, default: int) -> int:
    value = config.get(key, default)
    return int(value) if isinstance(value, (str, int, float)) else default


def _float_config(config: dict[str, object], key: str, default: float) -> float:
    value = config.get(key, default)
    return float(value) if isinstance(value, (str, int, float)) else default
