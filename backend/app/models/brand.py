import uuid
from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base, TimestampMixin, UUIDPrimaryKey


class BrandProfile(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "brand_profiles"
    __table_args__ = (UniqueConstraint("client_id", "version", name="uq_brand_profiles_client_version"),)

    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    voice_rules: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    tone: Mapped[str] = mapped_column(String(120), default="professional", nullable=False)
    banned_words: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    banned_claims: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    icp: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    offer: Mapped[str | None] = mapped_column(Text)
    positioning: Mapped[str | None] = mapped_column(Text)
    proof_points: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    content_pillars: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    change_reason: Mapped[str | None] = mapped_column(Text)


class BrandKit(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "brand_kits"

    client_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), unique=True, index=True
    )
    logo_url: Mapped[str] = mapped_column(Text, default="/api/v1/admin/logos/default.svg", nullable=False)
    primary_color: Mapped[str] = mapped_column(String(24), default="#0f172a", nullable=False)
    secondary_color: Mapped[str] = mapped_column(String(24), default="#1e293b", nullable=False)
    accent_color: Mapped[str] = mapped_column(String(24), default="#38bdf8", nullable=False)
    font_family: Mapped[str] = mapped_column(String(120), default="Inter, sans-serif", nullable=False)
    tagline: Mapped[str | None] = mapped_column(String(240))
    handles: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    founder_name: Mapped[str | None] = mapped_column(String(140))
    founder_title: Mapped[str | None] = mapped_column(String(180))
    founder_bio: Mapped[str | None] = mapped_column(Text)


class BrandRuleProposal(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "brand_rule_proposals"

    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    feedback_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("feedback.id", ondelete="SET NULL"), nullable=True)
    rule_text: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="voice_rule", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(120))
    applied_profile_version: Mapped[int | None] = mapped_column(Integer)


class KnowledgeChunk(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "knowledge_chunks"

    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32), default="kb", nullable=False)
    source: Mapped[str] = mapped_column(String(200), default="manual", nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(768), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(80), default="hash-768", nullable=False)
