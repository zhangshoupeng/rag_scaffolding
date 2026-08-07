# Architecture

## Runtime Shape

The repository is a modular monolith deployed as three stateless processes:

```text
Browser / API client
        |
   Web + FastAPI ------- PostgreSQL metadata + lexical search
        |                         |
        +---- Redis ---- Celery Worker ---- S3 / MinIO
        |                         |
        +---- VectorStore contract +---- pgvector
                                  +---- Qdrant / Milvus / OpenSearch
                                  |
                          Parser and model endpoints
```

API and Worker share domain models and service interfaces. This keeps transactions and policy enforcement understandable while allowing independent scaling. A future dedicated retrieval service can implement the same Retriever contract without changing public APIs.

## Ingestion State Machine

`queued -> scanning -> parsing -> chunking -> embedding -> indexing -> ready`

Every job has a tenant-scoped idempotency key and persisted stage. Repeated delivery is expected. New chunks belong to an immutable Document Version; `Document.active_version_id` changes only after all batches are committed. Failed re-indexes therefore do not remove the last queryable version.

Uploaded bytes are retained in object storage. Parsed text and structural metadata remain in PostgreSQL to make re-chunking deterministic. Deletion first clears the active version and then permits asynchronous object cleanup.

## Retrieval

The default pipeline creates query embeddings using the Knowledge Base profile, runs vector and tokenized full-text retrieval, combines ranks with Reciprocal Rank Fusion, optionally reranks candidates, and expands selected child chunks with parent context. Vector adapters return only chunk IDs and scores. The service hydrates those IDs from PostgreSQL and rechecks tenant, Knowledge Base, deletion state, and active Document Version before any result can enter generation.

PostgreSQL uses expression HNSW indexes scoped to immutable Embedding Profiles. External stores keep vectors plus the minimum filtering payload; PostgreSQL remains the source of truth for text, versioning, permissions, and citations. Filtered approximate search must be benchmarked against exact search before changing HNSW parameters. SQLite uses a bounded Python fallback only for tests and local UI development.

## Tenant Boundary

Every tenant-owned record includes `tenant_id`. Request authentication establishes the tenant before resource queries, and services still include explicit tenant predicates. PostgreSQL policies provide a second boundary through the connection-scoped `app.current_tenant_id` context. FastAPI resets that context before returning a pooled connection; worker tasks do the same after processing. Worker messages contain IDs and the tenant ID rather than document text or credentials and establish the context before loading a job.

Global identity and authentication lookup tables are not protected by tenant RLS because login and API Key resolution happen before tenant context exists. They are not exposed by unscoped resource endpoints.

## Versioned Configuration

RAG Apps bind Knowledge Bases, system Prompt, retrieval parameters and provider/model identifiers. Publishing increments the application version. Evaluation runs copy the relevant configuration so historical results remain interpretable after edits.

Model and vector-store credentials are encrypted with a deployment-level key. Provider and VectorStore interfaces are protocol-based; application code does not import individual cloud-vendor SDKs. An Embedding Profile fixes the model, dimensions, metric, vector backend, and index parameters. Moving existing content to a different profile requires re-ingestion rather than mutating the active index in place.
