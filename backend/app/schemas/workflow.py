import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class WorkflowStartRequest(BaseModel):
    workflow_name: Literal["onboarding", "content", "personal_brand", "lead_generation"]
    campaign_id: uuid.UUID | None = None
    brief: str | None = None
    channel: Literal["linkedin", "blog", "newsletter"] = "linkedin"
    asset_type: Literal["linkedin_post", "blog", "newsletter"] = "linkedin_post"
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)
    run_inline: bool = True
    extra: dict = Field(default_factory=dict)


class WorkflowStepRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    run_id: uuid.UUID
    step_name: str
    attempt: int
    status: str
    input_summary: dict
    output_summary: dict
    error: str | None
    latency_ms: int
    started_at: datetime
    finished_at: datetime | None


class LLMCallRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID | None
    run_id: uuid.UUID | None
    agent_name: str
    prompt_version: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int
    status: str
    error: str | None
    created_at: datetime


class WorkflowRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    campaign_id: uuid.UUID | None
    workflow_name: str
    thread_id: str
    idempotency_key: str
    status: str
    input_payload: dict
    state_summary: dict
    interrupt_payload: dict | None
    attempts: int
    heartbeat_at: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    created_at: datetime
    steps: list[WorkflowStepRead] = Field(default_factory=list)
    llm_calls: list[LLMCallRead] = Field(default_factory=list)
