"""Force tenant RLS for application runtime connections."""

from alembic import op

revision = "0003_force_tenant_rls"
down_revision = "0002_vector_backends"
branch_labels = None
depends_on = None

TENANT_TABLES = (
    "provider_configs",
    "embedding_profiles",
    "knowledge_bases",
    "knowledge_base_grants",
    "documents",
    "document_versions",
    "chunks",
    "ingestion_jobs",
    "rag_apps",
    "conversations",
    "messages",
    "citations",
    "evaluation_datasets",
    "evaluation_cases",
    "evaluation_runs",
    "feedback",
    "audit_events",
    "vector_backend_configs",
)


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TENANT_TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TENANT_TABLES:
        op.execute(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY')
