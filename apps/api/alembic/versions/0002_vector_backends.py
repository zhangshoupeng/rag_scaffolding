"""Add configurable vector backends and search indexes."""

import sqlalchemy as sa

from alembic import op

revision = "0002_vector_backends"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "vector_backend_configs" not in tables:
        op.create_table(
            "vector_backend_configs",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("tenant_id", sa.String(length=36), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("backend_type", sa.String(length=30), nullable=False),
            sa.Column("endpoint", sa.String(length=500), nullable=True),
            sa.Column("api_key_encrypted", sa.Text(), nullable=True),
            sa.Column("collection_prefix", sa.String(length=60), nullable=False),
            sa.Column("config", sa.JSON(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("tenant_id", "name"),
        )
        op.create_index(
            "ix_vector_backend_configs_tenant_id",
            "vector_backend_configs",
            ["tenant_id"],
        )

    profile_columns = {
        column["name"] for column in sa.inspect(bind).get_columns("embedding_profiles")
    }
    if "vector_backend_id" not in profile_columns:
        op.add_column(
            "embedding_profiles",
            sa.Column("vector_backend_id", sa.String(length=36), nullable=True),
        )
        op.create_foreign_key(
            "fk_embedding_profiles_vector_backend",
            "embedding_profiles",
            "vector_backend_configs",
            ["vector_backend_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_index(
            "ix_embedding_profiles_vector_backend_id",
            "embedding_profiles",
            ["vector_backend_id"],
        )
    if "index_config" not in profile_columns:
        op.add_column(
            "embedding_profiles",
            sa.Column("index_config", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        )

    if bind.dialect.name == "postgresql":
        op.execute('ALTER TABLE "vector_backend_configs" ENABLE ROW LEVEL SECURITY')
        op.execute('DROP POLICY IF EXISTS tenant_isolation ON "vector_backend_configs"')
        op.execute(
            'CREATE POLICY tenant_isolation ON "vector_backend_configs" '
            "USING (tenant_id = current_setting('app.current_tenant_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true))"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_chunks_search_tokens_gin "
            "ON chunks USING gin (to_tsvector('simple', search_tokens))"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_chunks_search_tokens_gin")
    with op.batch_alter_table("embedding_profiles") as batch:
        batch.drop_index("ix_embedding_profiles_vector_backend_id")
        batch.drop_constraint("fk_embedding_profiles_vector_backend", type_="foreignkey")
        batch.drop_column("index_config")
        batch.drop_column("vector_backend_id")
    op.drop_index("ix_vector_backend_configs_tenant_id", table_name="vector_backend_configs")
    op.drop_table("vector_backend_configs")
