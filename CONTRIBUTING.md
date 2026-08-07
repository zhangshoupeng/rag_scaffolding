# Contributing

## Development setup

```bash
cp .env.example .env
uv sync --package rag-scaffolding-api --extra dev
<!-- scaffold:web:start -->
cd apps/web && npm ci
<!-- scaffold:web:end -->
```

Run `uv run --package rag-scaffolding-api rag-scaffold doctor` before starting the stack.

## Change workflow

1. Create a focused branch from `main`.
2. Add tests for behavioral changes and migrations for schema changes.
3. Run `make lint`, `make test`, `docker compose config --quiet`, and the relevant build.
4. Update `CHANGELOG.md` under `Unreleased` for user-visible changes.
5. Open a pull request that describes behavior, risk, migration impact, and rollback steps.

Do not commit `.env`, credentials, generated databases, build output, or unresolved Copier
conflict markers. Security reports should follow `SECURITY.md` instead of public issues.

## Database changes

Application connections are subject to PostgreSQL RLS. New tenant-owned tables must include a
non-null `tenant_id`, an index, an RLS policy, and a two-tenant integration test. Migration code
must work from an empty database and from the previous released revision.

## Template changes

Run the Copier smoke tests for both the default profile and the minimal profile. Keep template
tasks idempotent because Copier runs them again during updates. Release template changes with a
PEP 440 compatible Git tag so generated projects can use `copier update`.

Release tags use `vX.Y.Z`. Update the API, Web, and Helm versions plus `CHANGELOG.md` before
creating the tag; the release workflow publishes images, provenance, SBOM, source, and chart
artifacts.
