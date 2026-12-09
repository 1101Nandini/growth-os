"""Initial client, brand profile and campaign tables."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "clients",
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("industry", sa.String(length=120), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("autonomy_policy", sa.String(length=32), nullable=False),
        sa.Column("monthly_budget_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("settings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clients")),
        sa.UniqueConstraint("slug", name=op.f("uq_clients_slug")),
    )
    op.create_index(op.f("ix_clients_slug"), "clients", ["slug"], unique=True)
    op.create_table(
        "brand_profiles",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("voice_rules", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("tone", sa.String(length=120), nullable=False),
        sa.Column("banned_words", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("banned_claims", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("icp", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("offer", sa.Text(), nullable=True),
        sa.Column("positioning", sa.Text(), nullable=True),
        sa.Column("proof_points", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("content_pillars", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_brand_profiles_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_brand_profiles")),
        sa.UniqueConstraint("client_id", "version", name="uq_brand_profiles_client_version"),
    )
    op.create_index(op.f("ix_brand_profiles_client_id"), "brand_profiles", ["client_id"], unique=False)
    op.create_table(
        "campaigns",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("service", sa.String(length=32), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("kpis", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=True),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_campaigns_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_campaigns")),
    )
    op.create_index(op.f("ix_campaigns_client_id"), "campaigns", ["client_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_campaigns_client_id"), table_name="campaigns")
    op.drop_table("campaigns")
    op.drop_index(op.f("ix_brand_profiles_client_id"), table_name="brand_profiles")
    op.drop_table("brand_profiles")
    op.drop_index(op.f("ix_clients_slug"), table_name="clients")
    op.drop_table("clients")
