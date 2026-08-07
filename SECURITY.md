# Security Policy

## Reporting

Do not open public issues containing credentials, tenant data or an exploitable vulnerability. Send a private security advisory through the repository hosting provider.

## Deployment Requirements

- Replace all development secrets and store them in a secret manager.
- Use TLS at the ingress and private networking for PostgreSQL, Redis, S3, ClamAV and model endpoints.
- Run the API with a non-owner PostgreSQL role so row-level security policies apply.
- Restrict the migration role to deployment jobs and never expose it to API or Worker pods.
- Keep raw prompts and document content out of logs. OpenTelemetry attributes should contain IDs and timings only.
- Configure OIDC redirect URIs exactly and invite accounts before allowing SSO login.
- Scan uploaded content and enforce request, decompression and model token limits.
- Review crawler DNS and egress policies. Application SSRF checks are not a replacement for network policy.

API Keys are bearer credentials. They are shown once, hashed at rest, scoped, auditable and revocable. Provider credentials are encrypted at rest but remain decryptable by API and Worker processes; production access to those workloads must therefore be restricted.

`api_keys` is an authentication control-plane table and does not use tenant RLS because a key hash must be resolved before tenant context exists. It is not exposed through an unscoped listing endpoint; all management operations still require an authenticated principal and explicit tenant predicates. The outbox also omits RLS so the Dispatcher can scan all tenants, but stores only allow-listed task names and opaque IDs rather than documents, prompts or credentials.
