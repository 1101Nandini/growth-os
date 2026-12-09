"""Scope workflow idempotency keys to the tenant."""

from alembic import op

revision = "0003_tenant_run_keys"
down_revision = "0002_full_domain_schema"


def upgrade() -> None:
    op.create_unique_constraint("uq_workflow_runs_client_key", "workflow_runs", ["client_id", "idempotency_key"])
    op.drop_index("ix_workflow_runs_idempotency_key", table_name="workflow_runs")
    op.drop_constraint("uq_workflow_runs_idempotency_key", "workflow_runs", type_="unique")


def downgrade() -> None:
    op.create_unique_constraint("uq_workflow_runs_idempotency_key", "workflow_runs", ["idempotency_key"])
    op.create_index("ix_workflow_runs_idempotency_key", "workflow_runs", ["idempotency_key"], unique=True)
    op.drop_constraint("uq_workflow_runs_client_key", "workflow_runs", type_="unique")
