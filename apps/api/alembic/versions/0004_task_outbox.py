"""Add the transactional task outbox."""

import sqlalchemy as sa

from alembic import op

revision = "0004_task_outbox"
down_revision = "0003_force_tenant_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Authentication must resolve a globally unique key hash before a tenant
        # context exists. Management endpoints still apply tenant predicates.
        op.execute('ALTER TABLE "api_keys" NO FORCE ROW LEVEL SECURITY')
        op.execute('ALTER TABLE "api_keys" DISABLE ROW LEVEL SECURITY')
    if "outbox_events" in set(sa.inspect(bind).get_table_names()):
        return
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("task_name", sa.String(length=160), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_outbox_events_tenant_id", "outbox_events", ["tenant_id"])
    op.create_index(
        "ix_outbox_events_pending",
        "outbox_events",
        ["published_at", "available_at", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_outbox_events_pending", table_name="outbox_events")
    op.drop_index("ix_outbox_events_tenant_id", table_name="outbox_events")
    op.drop_table("outbox_events")
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "api_keys" ENABLE ROW LEVEL SECURITY')
        op.execute('ALTER TABLE "api_keys" FORCE ROW LEVEL SECURITY')
