import uuid
from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class KPIItem(BaseModel):
    metric: str
    target: float
    baseline: float = 0.0
    category: Literal["outcome", "vanity"] = "outcome"


class ContentSlot(BaseModel):
    slot_key: str
    channel: Literal["linkedin", "blog", "newsletter"] = "linkedin"
    asset_type: Literal["linkedin_post", "blog", "newsletter"] = "linkedin_post"
    pillar: str
    topic: str
    hook_angle: str
    target_audience: str


class CampaignPlan(BaseModel):
    name: str
    service: Literal["content", "personal_brand", "lead_gen"] = "content"
    objective: str
    target_audience: str
    content_pillars: list[str] = Field(min_length=1)
    channels: list[str] = Field(min_length=1)
    timeline_days: int = 30
    kpis: list[KPIItem] = Field(min_length=1)
    content_slots: list[ContentSlot] = Field(default_factory=list)


class CampaignCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    service: Literal["content", "personal_brand", "lead_gen"] = "content"
    goal: str = Field(min_length=5)
    kpis: list[KPIItem] = Field(default_factory=list)
    starts_on: date | None = None
    ends_on: date | None = None


class CampaignRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    name: str
    service: str
    goal: str
    kpis: list
    plan: dict
    baseline_metrics: dict
    status: str
    starts_on: date | None
    ends_on: date | None


class KPIProgress(BaseModel):
    metric: str
    category: str
    actual: float
    target: float
    prorated_target: float
    baseline: float
    attainment_pct: float


class ScorecardRead(BaseModel):
    campaign_id: uuid.UUID
    campaign_name: str
    verdict: Literal["too_early", "exceeding", "on_track", "underperforming"]
    summary: str
    elapsed_pct: float
    kpis: list[KPIProgress]
    vanity_metrics: dict[str, float]
    voice_drift_avg_edit_distance: float
