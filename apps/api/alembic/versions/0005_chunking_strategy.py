"""Add configurable chunking strategies."""

import sqlalchemy as sa

from alembic import op

revision = "0005_chunking_strategy"
down_revision = "0004_task_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("knowledge_bases")}
    if "chunk_strategy" not in columns:
        op.add_column(
            "knowledge_bases",
            sa.Column(
                "chunk_strategy",
                sa.String(length=40),
                nullable=False,
                server_default="token_window",
            ),
        )


def downgrade() -> None:
    columns = {
        column["name"]
        for column in sa.inspect(op.get_bind()).get_columns("knowledge_bases")
    }
    if "chunk_strategy" in columns:
        op.drop_column("knowledge_bases", "chunk_strategy")
