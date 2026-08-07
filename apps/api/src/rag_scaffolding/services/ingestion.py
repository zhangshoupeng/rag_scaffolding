import asyncio
import hashlib
from io import BytesIO

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.core.config import get_settings
from rag_scaffolding.db.session import SessionLocal, reset_tenant_context, set_tenant_context
from rag_scaffolding.models.entities import (
    Chunk,
    Document,
    DocumentVersion,
    EmbeddingProfile,
    IngestionJob,
    JobStatus,
    KnowledgeBase,
    ProviderConfig,
)
from rag_scaffolding.services.crawler import crawl
from rag_scaffolding.services.parsers import parse_document as parse_with_registered_parser
from rag_scaffolding.services.providers import embedding_provider
from rag_scaffolding.services.quotas import enforce_resource_quotas
from rag_scaffolding.services.storage import get_object_store
from rag_scaffolding.services.text import resolve_chunking_strategy, search_tokens
from rag_scaffolding.services.vector_stores import VectorRecord
from rag_scaffolding.services.vector_stores.registry import resolve_vector_store


async def parse_document(
    data: bytes, filename: str, content_type: str
) -> tuple[str, dict[str, object]]:
    parsed = await parse_with_registered_parser(data, filename, content_type)
    return parsed.text, parsed.metadata


async def _scan(data: bytes) -> None:
    settings = get_settings()
    if not settings.clamav_host:
        return
    try:
        import clamd
    except ImportError as exc:
        raise RuntimeError("ClamAV is configured but clamd is not installed") from exc
    scanner = clamd.ClamdNetworkSocket(settings.clamav_host, settings.clamav_port)
    result = await asyncio.to_thread(scanner.instream, BytesIO(data))
    status = result.get("stream", ("ERROR", "Invalid ClamAV response"))
    if status[0] != "OK":
        raise RuntimeError(f"Malware scan failed: {status[1]}")


async def process_ingestion(job_id: str, tenant_id: str | None = None) -> None:
    async with SessionLocal() as session:
        active_tenant_id = tenant_id
        job = None
        try:
            if tenant_id:
                await set_tenant_context(session, tenant_id)
            job = await session.get(IngestionJob, job_id)
            if not job or job.status in {JobStatus.ready, JobStatus.cancelled}:
                return
            await set_tenant_context(session, job.tenant_id)
            active_tenant_id = job.tenant_id
            job.attempts += 1
            version = await session.get(DocumentVersion, job.document_version_id)
            if not version:
                raise RuntimeError("Document version no longer exists")
            document = await session.get(Document, version.document_id)
            if not document:
                raise RuntimeError("Document no longer exists")
            knowledge_base = await session.get(KnowledgeBase, document.knowledge_base_id)
            if not knowledge_base:
                raise RuntimeError("Knowledge base no longer exists")

            job.status = JobStatus.scanning
            job.stage = "scanning"
            job.progress = 0.1
            await session.commit()
            if document.source_type == "url":
                crawl_options = version.parsed_metadata
                pages = await crawl(
                    document.source_uri or "",
                    max_pages=_metadata_int(crawl_options, "max_pages", 20),
                    max_depth=_metadata_int(crawl_options, "max_depth", 1),
                )
                text = "\n\n".join(
                    f"# {page.title}\nSource: {page.url}\n\n{page.text}" for page in pages
                )
                metadata: dict[str, object] = {"parser": "crawler", "pages": len(pages)}
            else:
                if not version.object_key:
                    raise RuntimeError("Uploaded object is missing")
                data = await asyncio.to_thread(get_object_store().get, version.object_key)
                await _scan(data)
                job.status = JobStatus.parsing
                job.stage = "parsing"
                job.progress = 0.25
                await session.commit()
                content_type = str(
                    version.parsed_metadata.get("content_type", "application/octet-stream")
                )
                text, metadata = await parse_document(data, document.name, content_type)

            content_sha256 = hashlib.sha256(text.encode()).hexdigest()
            duplicate = await session.scalar(
                select(DocumentVersion).where(
                    DocumentVersion.document_id == document.id,
                    DocumentVersion.sha256 == content_sha256,
                    DocumentVersion.id != version.id,
                )
            )
            if duplicate:
                if duplicate.status != JobStatus.ready:
                    raise RuntimeError(
                        "Identical document content already exists in a non-ready version"
                    )
                version.raw_text = None
                version.parsed_metadata = {
                    **version.parsed_metadata,
                    **metadata,
                    "content_sha256": content_sha256,
                    "deduplicated_version_id": duplicate.id,
                }
                version.status = JobStatus.cancelled
                document.active_version_id = duplicate.id
                job.status = JobStatus.ready
                job.stage = "unchanged"
                job.progress = 1
                await session.commit()
                return

            if document.source_type == "url":
                source_bytes = len(text.encode())
                await enforce_resource_quotas(
                    session,
                    tenant_id=job.tenant_id,
                    settings=get_settings(),
                    increments={"storage_bytes": source_bytes},
                )
                version.size_bytes = source_bytes

            version.raw_text = text
            version.parsed_metadata = {
                **version.parsed_metadata,
                **metadata,
                "content_sha256": content_sha256,
            }
            version.sha256 = content_sha256
            job.status = JobStatus.chunking
            job.stage = "chunking"
            job.progress = 0.45
            await session.commit()

            chunks = resolve_chunking_strategy(knowledge_base.chunk_strategy).chunk(
                text,
                chunk_size=knowledge_base.chunk_size,
                overlap=knowledge_base.chunk_overlap,
            )
            await session.execute(delete(Chunk).where(Chunk.document_version_id == version.id))
            profile = (
                await session.get(EmbeddingProfile, knowledge_base.embedding_profile_id)
                if knowledge_base.embedding_profile_id
                else None
            )
            provider_config = (
                await session.get(ProviderConfig, profile.provider_id)
                if profile and profile.provider_id
                else None
            )
            embedder = embedding_provider(provider_config)
            dimension = profile.dimensions if profile else 384
            model = profile.model if profile else "local-hash-development"
            binding = await resolve_vector_store(session, tenant_id=job.tenant_id, profile=profile)
            await binding.store.ensure_index(session, binding.spec)
            await binding.store.delete_version(session, binding.spec, version.id)
            job.status = JobStatus.embedding
            job.stage = "embedding"
            job.progress = 0.6
            await session.commit()
            for batch_start in range(0, len(chunks), 64):
                batch = chunks[batch_start : batch_start + 64]
                vectors = await embedder.embed(
                    model=model, texts=[chunk.content for chunk in batch], dimensions=dimension
                )
                stored_chunks: list[Chunk] = []
                for item, vector in zip(batch, vectors, strict=True):
                    stored_chunk = Chunk(
                        tenant_id=job.tenant_id,
                        knowledge_base_id=knowledge_base.id,
                        document_version_id=version.id,
                        embedding_profile_id=profile.id if profile else None,
                        ordinal=item.ordinal,
                        content=item.content,
                        parent_content=item.parent_content,
                        token_count=item.token_count,
                        search_tokens=search_tokens(item.content),
                        page_number=item.page_number,
                        section=item.section,
                        embedding=vector if binding.store.stores_vectors_in_chunks else None,
                    )
                    session.add(stored_chunk)
                    stored_chunks.append(stored_chunk)
                await session.flush()
                await binding.store.upsert(
                    session,
                    binding.spec,
                    [
                        VectorRecord(
                            chunk_id=stored_chunk.id,
                            vector=vector,
                            tenant_id=job.tenant_id,
                            knowledge_base_id=knowledge_base.id,
                            document_version_id=version.id,
                        )
                        for stored_chunk, vector in zip(stored_chunks, vectors, strict=True)
                    ],
                )
                job.progress = 0.6 + 0.3 * min(1, (batch_start + len(batch)) / max(1, len(chunks)))
                await session.commit()

            job.status = JobStatus.indexing
            job.stage = "indexing"
            job.progress = 0.95
            await session.commit()
            document.active_version_id = version.id
            version.status = JobStatus.ready
            job.status = JobStatus.ready
            job.stage = "ready"
            job.progress = 1
            await session.commit()
        except Exception as exc:
            await session.rollback()
            if active_tenant_id:
                await set_tenant_context(session, active_tenant_id)
            job = await session.get(IngestionJob, job_id)
            if job:
                job.status = JobStatus.failed
                job.stage = "failed"
                job.error_code = type(exc).__name__
                job.error_message = str(exc)[:4000]
                version = await session.get(DocumentVersion, job.document_version_id)
                if version:
                    version.status = JobStatus.failed
                await session.commit()
            raise
        finally:
            await reset_tenant_context(session)


async def next_document_version(session: AsyncSession, document_id: str) -> int:
    value = await session.scalar(
        select(func.max(DocumentVersion.version)).where(DocumentVersion.document_id == document_id)
    )
    return int(value or 0) + 1


def _metadata_int(metadata: dict[str, object], key: str, default: int) -> int:
    value = metadata.get(key, default)
    return int(value) if isinstance(value, (str, int, float)) else default
