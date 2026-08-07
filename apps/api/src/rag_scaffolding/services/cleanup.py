import asyncio

from sqlalchemy import delete, select

from rag_scaffolding.db.session import SessionLocal, reset_tenant_context, set_tenant_context
from rag_scaffolding.models.entities import (
    Chunk,
    Citation,
    Document,
    DocumentVersion,
    EmbeddingProfile,
)
from rag_scaffolding.services.storage import get_object_store
from rag_scaffolding.services.vector_stores.registry import resolve_vector_store


async def cleanup_deleted_document(document_id: str, tenant_id: str) -> None:
    async with SessionLocal() as session:
        try:
            await set_tenant_context(session, tenant_id)
            document = await session.scalar(
                select(Document).where(
                    Document.id == document_id,
                    Document.tenant_id == tenant_id,
                )
            )
            if not document or document.deleted_at is None:
                return

            versions = list(
                (
                    await session.scalars(
                        select(DocumentVersion).where(
                            DocumentVersion.document_id == document.id,
                            DocumentVersion.tenant_id == tenant_id,
                        )
                    )
                ).all()
            )
            for version in versions:
                profile_id = await session.scalar(
                    select(Chunk.embedding_profile_id)
                    .where(
                        Chunk.document_version_id == version.id,
                        Chunk.tenant_id == tenant_id,
                    )
                    .limit(1)
                )
                profile = (
                    await session.scalar(
                        select(EmbeddingProfile).where(
                            EmbeddingProfile.id == profile_id,
                            EmbeddingProfile.tenant_id == tenant_id,
                        )
                    )
                    if profile_id
                    else None
                )
                binding = await resolve_vector_store(
                    session,
                    tenant_id=tenant_id,
                    profile=profile,
                )
                await binding.store.delete_version(session, binding.spec, version.id)
                if version.object_key:
                    await asyncio.to_thread(get_object_store().delete, version.object_key)
                    version.object_key = None
                version.raw_text = None
                version.size_bytes = 0

            chunk_ids = list(
                (
                    await session.scalars(
                        select(Chunk.id).where(
                            Chunk.document_version_id.in_([item.id for item in versions]),
                            Chunk.tenant_id == tenant_id,
                        )
                    )
                ).all()
            )
            if chunk_ids:
                await session.execute(
                    delete(Citation).where(
                        Citation.tenant_id == tenant_id,
                        Citation.chunk_id.in_(chunk_ids),
                    )
                )
                await session.execute(
                    delete(Chunk).where(
                        Chunk.tenant_id == tenant_id,
                        Chunk.id.in_(chunk_ids),
                    )
                )
            await session.commit()
        finally:
            await reset_tenant_context(session)
