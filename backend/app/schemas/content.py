import uuid
from datetime import datetime
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class DraftOutput(BaseModel):
    title: str = Field(description="Internal title for the content asset")
    hook_variants: list[str] = Field(min_length=2, max_length=2)
    body: str = Field(min_length=40)
    call_to_action: str | None = None
    hashtags: list[str] = Field(default_factory=list, max_length=8)


class QualityEvaluation(BaseModel):
    score: int = Field(ge=0, le=100)
    factuality: int = Field(ge=0, le=100)
    voice_match: int = Field(ge=0, le=100)
    audience_relevance: int = Field(ge=0, le=100)
    channel_fit: int = Field(ge=0, le=100)
    risk_level: Literal["low", "medium", "high", "critical"]
    feedback_addressed: bool = True
    issues: list[str] = Field(default_factory=list)
    recommendation: Literal["approve", "revise", "human_review", "reject"]


class StatementAudit(BaseModel):
    statement_id: int
    assessment: Literal["general", "supported", "unsupported"]
    source_id: str | None
    quote: str | None


class GroundedQualityEvaluation(QualityEvaluation):
    statement_audits: list[StatementAudit]


class AssetVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    asset_id: uuid.UUID
    version: int
    hook_variants: list
    selected_hook: str | None
    body: str
    call_to_action: str | None
    hashtags: list
    parent_version_id: uuid.UUID | None
    feedback_id: uuid.UUID | None
    created_by: str
    prompt_version: str
    deterministic_checks: dict
    quality_scores: dict
    gate_decision: str
    gate_reasons: list
    created_at: datetime


class AssetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    campaign_id: uuid.UUID | None
    workflow_run_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    service: str
    asset_type: str
    channel: str
    title: str
    status: str
    current_version_id: uuid.UUID | None
    scheduled_at: datetime | None
    published_at: datetime | None
    external_id: str | None
    regen_count: int
    created_at: datetime
    latest_version: AssetVersionRead | None = None


class QueueItemRead(BaseModel):
    asset: AssetRead
    client_name: str
    client_slug: str
    autonomy_policy: str
    previous_version: AssetVersionRead | None = None


class ApproveRequest(BaseModel):
    notes: str | None = None
    selected_hook_index: int = Field(default=0, ge=0, le=1)
    override_reason: str | None = None


class EditApproveRequest(BaseModel):
    body: str = Field(min_length=20)
    selected_hook: str | None = None
    call_to_action: str | None = None
    notes: str | None = None
    override_reason: str | None = None


class RejectRequest(BaseModel):
    notes: str = Field(min_length=3)


class RegenerateRequest(BaseModel):
    feedback: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3)]
    source: Literal["operator", "digest", "email", "portal"] = "operator"
