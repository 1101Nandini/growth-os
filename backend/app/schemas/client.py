import uuid
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ClientCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)
    industry: str | None = None
    timezone: str = "UTC"
    autonomy_policy: Literal["autopilot", "review_by_exception", "full_review"] = "review_by_exception"
    monthly_budget_usd: Decimal = Field(default=Decimal("100.00"), ge=0)


class ClientRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    slug: str
    industry: str | None
    timezone: str
    autonomy_policy: str
    monthly_budget_usd: Decimal
    status: str
    is_demo: bool = False


class ClientSummaryRead(ClientRead):
    logo_url: str | None = None
    primary_color: str = "#0f172a"
    accent_color: str = "#38bdf8"
    pending_approvals: int = 0
    active_runs: int = 0
    monthly_spend_usd: Decimal = Decimal("0.00")
    published_assets: int = 0
    hot_leads: int = 0


class PolicyUpdate(BaseModel):
    autonomy_policy: Literal["autopilot", "review_by_exception", "full_review"]


class OnboardRequest(BaseModel):
    website_url: str | None = None
    founder_name: str | None = None
    founder_title: str | None = None
    founder_profile_text: str | None = None
    call_transcript: str | None = None
    target_audience: str | None = None
    services_offered: str | None = None
    campaign_goal: str | None = None
    tagline: str | None = None
    proof_points: list[str] = Field(default_factory=list)
    banned_words: list[str] = Field(default_factory=list)
    social_handles: dict[str, str] = Field(default_factory=dict)
    primary_color: str = "#0f172a"
    accent_color: str = "#38bdf8"
    logo_url: str | None = None
