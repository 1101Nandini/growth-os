import uuid
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class BrandProfileDraft(BaseModel):
    voice_rules: list[str] = Field(min_length=2, max_length=8)
    tone: str
    banned_words: list[str] = Field(default_factory=list)
    banned_claims: list[str] = Field(default_factory=list)
    icp_roles: list[str] = Field(default_factory=list)
    icp_industries: list[str] = Field(default_factory=list)
    icp_pain_points: list[str] = Field(default_factory=list)
    offer: str
    positioning: str
    proof_points: list[str] = Field(default_factory=list)
    content_pillars: list[str] = Field(min_length=2, max_length=6)
    tagline: str | None = None


class ProfileAudit(BaseModel):
    headline_suggestion: str
    about_summary: str
    gaps: list[str] = Field(default_factory=list)
    quick_wins: list[str] = Field(default_factory=list)


class BrandKitUpdate(BaseModel):
    logo_url: str | None = None
    primary_color: str | None = None
    secondary_color: str | None = None
    accent_color: str | None = None
    font_family: str | None = None
    tagline: str | None = None
    handles: dict[str, str] | None = None
    founder_name: str | None = None
    founder_title: str | None = None
    founder_bio: str | None = None


class BrandKitRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    logo_url: str
    primary_color: str
    secondary_color: str
    accent_color: str
    font_family: str
    tagline: str | None
    handles: dict
    founder_name: str | None
    founder_title: str | None
    founder_bio: str | None


class BrandProfileUpdate(BaseModel):
    tone: str | None = None
    voice_rules: list[str] | None = None
    banned_words: list[str] | None = None
    banned_claims: list[str] | None = None
    proof_points: list[str] | None = None
    content_pillars: list[str] | None = None
    positioning: str | None = None
    offer: str | None = None
    change_reason: str = "Operator updated Brand Brain"


class BrandProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    version: int
    voice_rules: list
    tone: str
    banned_words: list
    banned_claims: list
    icp: dict
    offer: str | None
    positioning: str | None
    proof_points: list
    content_pillars: list
    is_active: bool
    change_reason: str | None
    created_at: datetime


class BrandRuleProposalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    feedback_id: uuid.UUID | None
    rule_text: str
    category: str
    status: str
    reviewed_by: str | None
    applied_profile_version: int | None
    created_at: datetime


class KnowledgeCreate(BaseModel):
    kind: Literal["kb", "founder_note", "approved_asset"] = "kb"
    source: str = "operator_upload"
    content: str = Field(min_length=10)
