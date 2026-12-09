import uuid
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ParsedFeedback(BaseModel):
    primary_level: Literal["asset", "campaign", "brand", "mixed"]
    sentiment: Literal["positive", "negative", "neutral"]
    asset_instruction: str | None = None
    campaign_instruction: str | None = None
    brand_rule_candidate: str | None = None
    brand_rule_category: Literal["voice_rule", "banned_word", "banned_claim"] = "voice_rule"
    reasoning: str


class InsightCandidate(BaseModel):
    kind: Literal["hook", "format", "topic", "timing", "objection", "voice_drift"]
    statement: str
    confidence: float = Field(ge=0.0, le=1.0)


class InsightSet(BaseModel):
    insights: list[InsightCandidate] = Field(min_length=1, max_length=5)


class FeedbackCreate(BaseModel):
    raw_text: str = Field(min_length=2)
    asset_id: uuid.UUID | None = None
    campaign_id: uuid.UUID | None = None
    source: Literal["operator", "digest", "email", "portal"] = "operator"


class FeedbackRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    level: str
    target_type: str
    target_id: uuid.UUID | None
    source: str
    raw_text: str
    parsed: dict
    status: str
    created_at: datetime


class DigestFeedbackRequest(BaseModel):
    asset_id: uuid.UUID | None = None
    vote: Literal["up", "down", "regenerate"] = "down"
    note: str | None = None


class InsightRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    campaign_id: uuid.UUID | None
    kind: str
    statement: str
    evidence: dict
    confidence: float
    is_active: bool
    created_at: datetime
