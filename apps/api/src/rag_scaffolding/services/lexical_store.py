import math
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.models.entities import Chunk, Document, KnowledgeBase
from rag_scaffolding.services.text import search_tokens


@dataclass(frozen=True)
class LexicalHit:
    chunk_id: str
    score: float


class PostgresLexicalStore:
    async def search(
        self,
        session: AsyncSession,
        *,
        tenant_id: str,
        knowledge_base_ids: list[str],
        query: str,
        limit: int,
    ) -> list[LexicalHit]:
        if not knowledge_base_ids:
            return []
        base = (
            select(Chunk)
            .join(Document, Document.active_version_id == Chunk.document_version_id)
            .join(KnowledgeBase, KnowledgeBase.id == Chunk.knowledge_base_id)
            .where(
                Chunk.tenant_id == tenant_id,
                Chunk.knowledge_base_id.in_(knowledge_base_ids),
                Document.tenant_id == tenant_id,
                Document.deleted_at.is_(None),
                KnowledgeBase.tenant_id == tenant_id,
                KnowledgeBase.status == "active",
            )
        )
        terms = search_tokens(query)
        if session.bind and session.bind.dialect.name == "postgresql":
            ts_query = func.plainto_tsquery("simple", terms)
            rank = func.ts_rank_cd(func.to_tsvector("simple", Chunk.search_tokens), ts_query)
            rows = (
                await session.execute(
                    base.add_columns(rank.label("score"))
                    .where(func.to_tsvector("simple", Chunk.search_tokens).op("@@")(ts_query))
                    .order_by(rank.desc())
                    .limit(limit)
                )
            ).all()
            return [LexicalHit(chunk.id, float(score)) for chunk, score in rows]

        query_terms = set(terms.split())
        chunks = list((await session.scalars(base.limit(10000))).all())
        hits: list[LexicalHit] = []
        for chunk in chunks:
            chunk_terms = set(chunk.search_tokens.split())
            overlap = len(query_terms & chunk_terms)
            if overlap:
                score = overlap / math.sqrt(max(1, len(query_terms) * len(chunk_terms)))
                hits.append(LexicalHit(chunk.id, score))
        hits.sort(key=lambda item: item.score, reverse=True)
        return hits[:limit]
