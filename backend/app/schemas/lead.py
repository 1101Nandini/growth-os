import uuid
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class LeadCandidate(BaseModel):
    full_name: str
    title: str
    company: str
    company_domain: str
    email: str | None = None
    industry: str
    company_size: int = 50
    enrichment_summary: str = ""
    recent_news: str = ""
    enrichment_confidence: float = 0.85


class LeadResearchResult(BaseModel):
    candidates: list[LeadCandidate] = Field(min_length=1, max_length=8)


class FitSignals(BaseModel):
    role_match: bool
    industry_match: bool
    size_in_range: bool
    buying_trigger_present: bool
    pain_point_alignment: int = Field(ge=0, le=10)
    reasons: list[str] = Field(min_length=1)


class OutreachSequence(BaseModel):
    subject: str
    email_1: str = Field(min_length=40)
    followup_1: str = Field(min_length=30)
    followup_2: str = Field(min_length=30)
    referenced_post_title: str | None = None


class ReplyClassification(BaseModel):
    classification: Literal["positive", "objection", "not_now", "unsubscribe", "ooo"]
    confidence: float = Field(ge=0.0, le=1.0)
    objection_summary: str | None = None
    suggested_next_action: str


class LeadRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    campaign_id: uuid.UUID | None
    full_name: str
    title: str
    company: str
    company_domain: str
    email: str | None
    industry: str | None
    company_size: int
    enrichment: dict
    enrichment_confidence: float
    fit_signals: dict
    score: int
    score_breakdown: dict
    status: str
    followup_step: int
    next_followup_at: datetime | None
    created_at: datetime


class SimulateReplyRequest(BaseModel):
    body: str = Field(min_length=3)
