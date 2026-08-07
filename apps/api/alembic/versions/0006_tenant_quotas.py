"""Track source bytes for tenant quota enforcement."""

import sqlalchemy as sa

from alembic import op

revision = "0006_tenant_quotas"
down_revision = "0005_chunking_strategy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("document_versions")}
    if "size_bytes" not in columns:
        op.add_column(
            "document_versions",
            sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        )
        if bind.dialect.name == "postgresql":
            op.execute(
                """
                UPDATE document_versions
                SET size_bytes = CASE
                    WHEN parsed_metadata->>'size_bytes' ~ '^[0-9]+$'
                        THEN (parsed_metadata->>'size_bytes')::integer
                    WHEN raw_text IS NOT NULL THEN octet_length(raw_text)
                    ELSE 0
                END
                """
            )
        elif bind.dialect.name == "sqlite":
            op.execute(
                """
                UPDATE document_versions
                SET size_bytes = CASE
                    WHEN json_valid(parsed_metadata)
                         AND json_type(parsed_metadata, '$.size_bytes') IN ('integer', 'real')
                        THEN CAST(json_extract(parsed_metadata, '$.size_bytes') AS INTEGER)
                    WHEN raw_text IS NOT NULL THEN length(CAST(raw_text AS BLOB))
                    ELSE 0
                END
                """
            )


def downgrade() -> None:
    columns = {
        column["name"] for column in sa.inspect(op.get_bind()).get_columns("document_versions")
    }
    if "size_bytes" in columns:
        op.drop_column("document_versions", "size_bytes")
