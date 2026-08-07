# Architecture

## Runtime Shape

The repository is a modular monolith deployed as four stateless processes:

```text
Browser / API client
        |
   Web + FastAPI ------- PostgreSQL metadata + lexical search
                                  |
                           transactional outbox
                                  |
                             Dispatcher ---- Redis ---- Celery Worker ---- S3 / MinIO
                                  |                         |
                                  +---- VectorStore contract +---- pgvector
                                  +---- Qdrant / Milvus / OpenSearch
                                  |
                          Parser and model endpoints
```

API, Dispatcher and Worker share domain models and service interfaces. This keeps transactions and policy enforcement understandable while allowing independent scaling. A future dedicated retrieval service can implement the same Retriever contract without changing public APIs.

## Ingestion State Machine

`queued -> scanning -> parsing -> chunking -> embedding -> indexing -> ready`

Every job has a tenant-scoped idempotency key and persisted stage. Repeated delivery is expected. New chunks belong to an immutable Document Version; `Document.active_version_id` changes only after all batches are committed. Failed re-indexes therefore do not remove the last queryable version.

Uploaded bytes are retained in object storage. Parsed text and structural metadata remain in PostgreSQL to make re-chunking deterministic. Deletion first clears the active version and then permits asynchronous object cleanup.

## Task Delivery

The API inserts an allow-listed outbox event in the same transaction as each queued ingestion or cleanup operation. A dedicated Dispatcher locks pending rows, publishes them to Celery, and marks them delivered. Broker failures retain the row with bounded exponential backoff. A crash between broker publish and the delivered marker can produce a duplicate, so task handlers are intentionally idempotent and delivery is at-least-once.

The outbox is infrastructure metadata rather than a tenant resource endpoint. It is not subject to tenant RLS so one Dispatcher can scan all tenants; payloads contain only task names and IDs, and the publisher rejects task names outside its allow-list.

## Retrieval

The default pipeline creates query embeddings using the Knowledge Base profile, runs vector and tokenized full-text retrieval, combines ranks with Reciprocal Rank Fusion, optionally reranks candidates, and expands selected child chunks with parent context. Vector adapters return only chunk IDs and scores. The service hydrates those IDs from PostgreSQL and rechecks tenant, Knowledge Base, deletion state, and active Document Version before any result can enter generation.

PostgreSQL uses expression HNSW indexes scoped to immutable Embedding Profiles. External stores keep vectors plus the minimum filtering payload; PostgreSQL remains the source of truth for text, versioning, permissions, and citations. Filtered approximate search must be benchmarked against exact search before changing HNSW parameters. SQLite uses a bounded Python fallback only for tests and local UI development.

Chat preparation commits the user message after retrieval, then streams the configured provider directly to the client. The assistant message and citations are committed only after the provider stream completes, so interrupted responses are not stored as complete answers. Native conversations include a bounded window of prior user and assistant messages; OpenAI-compatible requests use the history supplied by the caller.

## Tenant Boundary

Every tenant-owned record includes `tenant_id`. Request authentication establishes the tenant before resource queries, and services still include explicit tenant predicates. PostgreSQL policies provide a second boundary through the connection-scoped `app.current_tenant_id` context. FastAPI resets that context before returning a pooled connection; worker tasks do the same after processing. Worker messages contain IDs and the tenant ID rather than document text or credentials and establish the context before loading a job.

Global identity and authentication lookup tables are not protected by tenant RLS because login and API Key resolution happen before tenant context exists. They are not exposed by unscoped resource endpoints. CI migrates a real PostgreSQL database, connects as the non-owner runtime role, and verifies two-tenant reads, rejected cross-tenant writes, authentication lookup, and global outbox dispatch.

## Quotas And Backpressure

Resource quotas are evaluated per tenant for members, Knowledge Bases, Documents, RAG Apps, and retained source bytes. Create paths lock the tenant row before comparing persisted usage with the configured limit, which serializes competing requests and prevents a simple check-then-insert race. Document Version bytes count toward storage without increasing the Document count. A limit of zero means unlimited.

Chat requests use a Redis fixed-window counter keyed by tenant and minute. Redis applies the increment and expiry atomically; a rejected request includes `Retry-After`. Production fails closed with `503` when Redis cannot enforce the limit, while development fails open so local SQLite work does not require Redis. The usage endpoint reads PostgreSQL as the source of truth and does not rely on cached counters.

## Failure Recovery

Celery broker publish retries are disabled because the transactional outbox owns delivery retry and backoff. If Redis is unavailable, the event remains pending in PostgreSQL; after Redis recovers, the Dispatcher publishes it and marks it delivered. Workers use bounded object-store timeouts and task retries. A temporary MinIO failure therefore marks the attempt failed without activating a partial Document Version, then resumes the same idempotent job after storage recovery.

The full-stack integration suite runs these paths against PostgreSQL with RLS, Redis, MinIO, and a real Celery Worker. It stops and restarts Redis and MinIO during the test and verifies final chunks, raw text, active version, and outbox state rather than only checking process health.

## Versioned Configuration

RAG Apps bind Knowledge Bases, system Prompt, retrieval parameters and provider/model identifiers. Publishing increments the application version. Evaluation runs copy the relevant configuration so historical results remain interpretable after edits.

Model and vector-store credentials are encrypted with a deployment-level key. Provider and VectorStore interfaces are protocol-based; application code does not import individual cloud-vendor SDKs. An Embedding Profile fixes the model, dimensions, metric, vector backend, and index parameters. Moving existing content to a different profile requires re-ingestion rather than mutating the active index in place.

Document parsers, chunking strategies, object storage, Chat, Embedding, Rerank, and VectorStore implementations have explicit contracts. Projects can register a parser, named chunking strategy, or object-store factory without changing the ingestion state machine. Knowledge Bases persist the selected chunking strategy so re-ingestion remains deterministic; unknown strategies are rejected when a Knowledge Base is created.
