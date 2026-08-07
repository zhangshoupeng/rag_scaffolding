"""Create the initial enterprise RAG schema."""

from alembic import op
from rag_scaffolding.db.base import Base

revision = "0001_initial"
down_revision = None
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
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "postgresql":
        for table in TENANT_TABLES:
            op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
            op.execute(
                f'CREATE POLICY tenant_isolation ON "{table}" '
                "USING (tenant_id = current_setting('app.current_tenant_id', true)) "
                "WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true))"
            )


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())
