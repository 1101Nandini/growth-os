"""Full domain schema: brand kits, memory, workflows, assets, feedback, leads, outbox, observability."""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "0002_full_domain_schema"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "campaigns",
        sa.Column("plan", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column(
        "campaigns",
        sa.Column(
            "baseline_metrics",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )

    op.create_table(
        "brand_kits",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("logo_url", sa.Text(), nullable=False),
        sa.Column("primary_color", sa.String(length=24), nullable=False),
        sa.Column("secondary_color", sa.String(length=24), nullable=False),
        sa.Column("accent_color", sa.String(length=24), nullable=False),
        sa.Column("font_family", sa.String(length=120), nullable=False),
        sa.Column("tagline", sa.String(length=240), nullable=True),
        sa.Column("handles", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("founder_name", sa.String(length=140), nullable=True),
        sa.Column("founder_title", sa.String(length=180), nullable=True),
        sa.Column("founder_bio", sa.Text(), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_brand_kits_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_brand_kits")),
        sa.UniqueConstraint("client_id", name=op.f("uq_brand_kits_client_id")),
    )
    op.create_index(op.f("ix_brand_kits_client_id"), "brand_kits", ["client_id"], unique=True)

    op.create_table(
        "knowledge_chunks",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=200), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("embedding", Vector(768), nullable=False),
        sa.Column("embedding_model", sa.String(length=80), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_knowledge_chunks_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_chunks")),
    )
    op.create_index(op.f("ix_knowledge_chunks_client_id"), "knowledge_chunks", ["client_id"], unique=False)

    op.create_table(
        "workflow_runs",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("workflow_name", sa.String(length=64), nullable=False),
        sa.Column("thread_id", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("input_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("state_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("interrupt_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], ondelete="SET NULL", name=op.f("fk_workflow_runs_campaign_id_campaigns")),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_workflow_runs_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_runs")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_workflow_runs_idempotency_key")),
        sa.UniqueConstraint("thread_id", name=op.f("uq_workflow_runs_thread_id")),
    )
    op.create_index(op.f("ix_workflow_runs_client_id"), "workflow_runs", ["client_id"], unique=False)
    op.create_index(op.f("ix_workflow_runs_idempotency_key"), "workflow_runs", ["idempotency_key"], unique=True)
    op.create_index(op.f("ix_workflow_runs_status"), "workflow_runs", ["status"], unique=False)
    op.create_index(op.f("ix_workflow_runs_thread_id"), "workflow_runs", ["thread_id"], unique=True)

    op.create_table(
        "workflow_steps",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("step_name", sa.String(length=80), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("input_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("output_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_workflow_steps_client_id_clients")),
        sa.ForeignKeyConstraint(["run_id"], ["workflow_runs.id"], ondelete="CASCADE", name=op.f("fk_workflow_steps_run_id_workflow_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_steps")),
    )
    op.create_index(op.f("ix_workflow_steps_client_id"), "workflow_steps", ["client_id"], unique=False)
    op.create_index(op.f("ix_workflow_steps_run_id"), "workflow_steps", ["run_id"], unique=False)

    op.create_table(
        "leads",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("company", sa.String(length=180), nullable=False),
        sa.Column("company_domain", sa.String(length=180), nullable=False),
        sa.Column("email", sa.String(length=200), nullable=True),
        sa.Column("industry", sa.String(length=120), nullable=True),
        sa.Column("company_size", sa.Integer(), nullable=False),
        sa.Column("enrichment", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("enrichment_confidence", sa.Float(), nullable=False),
        sa.Column("fit_signals", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("score_breakdown", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("followup_step", sa.Integer(), nullable=False),
        sa.Column("next_followup_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], ondelete="SET NULL", name=op.f("fk_leads_campaign_id_campaigns")),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_leads_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leads")),
    )
    op.create_index(op.f("ix_leads_campaign_id"), "leads", ["campaign_id"], unique=False)
    op.create_index(op.f("ix_leads_client_id"), "leads", ["client_id"], unique=False)
    op.create_index(op.f("ix_leads_status"), "leads", ["status"], unique=False)

    op.create_table(
        "lead_replies",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lead_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("classification", sa.String(length=32), nullable=False),
        sa.Column("objection_summary", sa.Text(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_lead_replies_client_id_clients")),
        sa.ForeignKeyConstraint(["lead_id"], ["leads.id"], ondelete="CASCADE", name=op.f("fk_lead_replies_lead_id_leads")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lead_replies")),
    )
    op.create_index(op.f("ix_lead_replies_client_id"), "lead_replies", ["client_id"], unique=False)
    op.create_index(op.f("ix_lead_replies_lead_id"), "lead_replies", ["lead_id"], unique=False)

    op.create_table(
        "feedback",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("level", sa.String(length=24), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source", sa.String(length=24), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("parsed", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_feedback_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_feedback")),
    )
    op.create_index(op.f("ix_feedback_client_id"), "feedback", ["client_id"], unique=False)

    op.create_table(
        "brand_rule_proposals",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("feedback_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("rule_text", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("reviewed_by", sa.String(length=120), nullable=True),
        sa.Column("applied_profile_version", sa.Integer(), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_brand_rule_proposals_client_id_clients")),
        sa.ForeignKeyConstraint(["feedback_id"], ["feedback.id"], ondelete="SET NULL", name=op.f("fk_brand_rule_proposals_feedback_id_feedback")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_brand_rule_proposals")),
    )
    op.create_index(op.f("ix_brand_rule_proposals_client_id"), "brand_rule_proposals", ["client_id"], unique=False)

    op.create_table(
        "assets",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("workflow_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("lead_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("slot_key", sa.String(length=120), nullable=True),
        sa.Column("service", sa.String(length=32), nullable=False),
        sa.Column("asset_type", sa.String(length=48), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("current_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("external_id", sa.String(length=160), nullable=True),
        sa.Column("regen_count", sa.Integer(), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], ondelete="SET NULL", name=op.f("fk_assets_campaign_id_campaigns")),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_assets_client_id_clients")),
        sa.ForeignKeyConstraint(["lead_id"], ["leads.id"], ondelete="SET NULL", name=op.f("fk_assets_lead_id_leads")),
        sa.ForeignKeyConstraint(["workflow_run_id"], ["workflow_runs.id"], ondelete="SET NULL", name=op.f("fk_assets_workflow_run_id_workflow_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assets")),
        sa.UniqueConstraint("workflow_run_id", "slot_key", name="uq_assets_run_slot"),
    )
    op.create_index(op.f("ix_assets_client_id"), "assets", ["client_id"], unique=False)
    op.create_index(op.f("ix_assets_status"), "assets", ["status"], unique=False)
    op.create_index(op.f("ix_assets_workflow_run_id"), "assets", ["workflow_run_id"], unique=False)

    op.create_table(
        "asset_versions",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("hook_variants", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("selected_hook", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("call_to_action", sa.Text(), nullable=True),
        sa.Column("hashtags", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("parent_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("feedback_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", sa.String(length=32), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
        sa.Column("deterministic_checks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("quality_scores", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("gate_decision", sa.String(length=32), nullable=False),
        sa.Column("gate_reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="CASCADE", name=op.f("fk_asset_versions_asset_id_assets")),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_asset_versions_client_id_clients")),
        sa.ForeignKeyConstraint(["feedback_id"], ["feedback.id"], ondelete="SET NULL", name=op.f("fk_asset_versions_feedback_id_feedback")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_asset_versions")),
        sa.UniqueConstraint("asset_id", "version", name="uq_asset_versions_asset_version"),
    )
    op.create_index(op.f("ix_asset_versions_asset_id"), "asset_versions", ["asset_id"], unique=False)
    op.create_index(op.f("ix_asset_versions_client_id"), "asset_versions", ["client_id"], unique=False)

    op.create_table(
        "reviews",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("operator", sa.String(length=120), nullable=False),
        sa.Column("edit_distance", sa.Float(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="CASCADE", name=op.f("fk_reviews_asset_id_assets")),
        sa.ForeignKeyConstraint(["asset_version_id"], ["asset_versions.id"], ondelete="CASCADE", name=op.f("fk_reviews_asset_version_id_asset_versions")),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_reviews_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reviews")),
    )
    op.create_index(op.f("ix_reviews_asset_id"), "reviews", ["asset_id"], unique=False)
    op.create_index(op.f("ix_reviews_asset_version_id"), "reviews", ["asset_version_id"], unique=False)
    op.create_index(op.f("ix_reviews_client_id"), "reviews", ["client_id"], unique=False)

    op.create_table(
        "metrics",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=24), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="SET NULL", name=op.f("fk_metrics_asset_id_assets")),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], ondelete="SET NULL", name=op.f("fk_metrics_campaign_id_campaigns")),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_metrics_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_metrics")),
    )
    op.create_index(op.f("ix_metrics_asset_id"), "metrics", ["asset_id"], unique=False)
    op.create_index(op.f("ix_metrics_campaign_id"), "metrics", ["campaign_id"], unique=False)
    op.create_index(op.f("ix_metrics_client_id"), "metrics", ["client_id"], unique=False)

    op.create_table(
        "insights",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], ondelete="SET NULL", name=op.f("fk_insights_campaign_id_campaigns")),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_insights_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_insights")),
    )
    op.create_index(op.f("ix_insights_client_id"), "insights", ["client_id"], unique=False)

    op.create_table(
        "digests",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("week_label", sa.String(length=32), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("magic_token", sa.Text(), nullable=False),
        sa.Column("magic_token_hash", sa.String(length=64), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("viewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_digests_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_digests")),
        sa.UniqueConstraint("magic_token_hash", name=op.f("uq_digests_magic_token_hash")),
    )
    op.create_index(op.f("ix_digests_client_id"), "digests", ["client_id"], unique=False)
    op.create_index(op.f("ix_digests_magic_token_hash"), "digests", ["magic_token_hash"], unique=True)

    op.create_table(
        "outbox_events",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("external_id", sa.String(length=160), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("adapter_mode", sa.String(length=24), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="CASCADE", name=op.f("fk_outbox_events_asset_id_assets")),
        sa.ForeignKeyConstraint(["asset_version_id"], ["asset_versions.id"], ondelete="CASCADE", name=op.f("fk_outbox_events_asset_version_id_asset_versions")),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_outbox_events_client_id_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outbox_events")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_outbox_events_idempotency_key")),
    )
    op.create_index(op.f("ix_outbox_events_asset_id"), "outbox_events", ["asset_id"], unique=False)
    op.create_index(op.f("ix_outbox_events_client_id"), "outbox_events", ["client_id"], unique=False)
    op.create_index(op.f("ix_outbox_events_idempotency_key"), "outbox_events", ["idempotency_key"], unique=True)
    op.create_index(op.f("ix_outbox_events_status"), "outbox_events", ["status"], unique=False)

    op.create_table(
        "llm_calls",
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("agent_name", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=24), nullable=False),
        sa.Column("model", sa.String(length=80), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(10, 6), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE", name=op.f("fk_llm_calls_client_id_clients")),
        sa.ForeignKeyConstraint(["run_id"], ["workflow_runs.id"], ondelete="SET NULL", name=op.f("fk_llm_calls_run_id_workflow_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_calls")),
    )
    op.create_index(op.f("ix_llm_calls_agent_name"), "llm_calls", ["agent_name"], unique=False)
    op.create_index(op.f("ix_llm_calls_client_id"), "llm_calls", ["client_id"], unique=False)
    op.create_index(op.f("ix_llm_calls_run_id"), "llm_calls", ["run_id"], unique=False)


def downgrade() -> None:
    op.drop_table("llm_calls")
    op.drop_table("outbox_events")
    op.drop_table("digests")
    op.drop_table("insights")
    op.drop_table("metrics")
    op.drop_table("reviews")
    op.drop_table("asset_versions")
    op.drop_table("assets")
    op.drop_table("brand_rule_proposals")
    op.drop_table("feedback")
    op.drop_table("lead_replies")
    op.drop_table("leads")
    op.drop_table("workflow_steps")
    op.drop_table("workflow_runs")
    op.drop_table("knowledge_chunks")
    op.drop_table("brand_kits")
    op.drop_column("campaigns", "baseline_metrics")
    op.drop_column("campaigns", "plan")
