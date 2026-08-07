# Changelog

All notable changes to this project are documented here. The format follows Keep a Changelog and
release versions follow Semantic Versioning.

## [Unreleased]

## [0.2.0] - 2026-08-07

### Added

- Copier-based project generation and update metadata.
- `rag-scaffold` commands for initialization, diagnostics, development, migrations, seeding, and
  tests.
- Document version upload, URL refresh, background cleanup, bounded chat history, and provider
  token streaming.
- Production configuration validation.
- Per-tenant member, Knowledge Base, Document, RAG App, storage, and chat-rate quotas with a usage
  API and Web console visualization.
- Browser end-to-end coverage against real FastAPI and Next.js processes.
- PostgreSQL, Redis, MinIO, outbox, and Celery recovery integration coverage.

### Changed

- Split the Web workspace into shared UI, overview, jobs, and chat modules.
- Made S3 timeouts and retry attempts configurable and assigned broker publishing retries to the
  transactional outbox.

## [0.1.0] - 2026-08-07

### Added

- Initial enterprise RAG reference implementation.
