import uuid
from datetime import datetime
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base, TimestampMixin, UUIDPrimaryKey


class Asset(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "assets"
    __table_args__ = (UniqueConstraint("workflow_run_id", "slot_key", name="uq_assets_run_slot"),)

    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    workflow_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workflow_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), nullable=True)
    slot_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    service: Mapped[str] = mapped_column(String(32), default="content", nullable=False)
    asset_type: Mapped[str] = mapped_column(String(48), default="linkedin_post", nullable=False)
    channel: Mapped[str] = mapped_column(String(32), default="linkedin", nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="draft", index=True, nullable=False)
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    regen_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class AssetVersion(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "asset_versions"
    __table_args__ = (UniqueConstraint("asset_id", "version", name="uq_asset_versions_asset_version"),)

    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    hook_variants: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    selected_hook: Mapped[str | None] = mapped_column(Text, nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    call_to_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    hashtags: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    parent_version_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    feedback_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("feedback.id", ondelete="SET NULL"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(32), default="agent", nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), default="content_creator.v1", nullable=False)
    deterministic_checks: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    quality_scores: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    gate_decision: Mapped[str] = mapped_column(String(32), default="human_review", nullable=False)
    gate_reasons: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)


class Review(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "reviews"

    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    asset_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("asset_versions.id", ondelete="CASCADE"), index=True)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    operator: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    edit_distance: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
