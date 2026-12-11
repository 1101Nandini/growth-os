import operator
from typing import Annotated, Any, TypedDict


class GrowthWorkflowState(TypedDict, total=False):
    workflow_run_id: str
    client_id: str
    campaign_id: str | None
    service: str  # content | personal_brand
    channel: str
    asset_type: str
    brief: str
    source_brief: str | None
    slot_key: str

    brand_profile: dict[str, Any]
    brand_kit: dict[str, Any]
    retrieved_knowledge: list[dict[str, Any]]
    insights: list[dict[str, Any]]

    campaign_plan: dict[str, Any]
    selected_slot: dict[str, Any]

    asset_id: str | None
    current_version_id: str | None
    current_version_num: int
    draft: dict[str, Any]
    draft_versions: Annotated[list[dict[str, Any]], operator.add]

    deterministic_checks: dict[str, Any]
    quality: dict[str, Any]
    quality_issues: Annotated[list[str], operator.add]
    gate_decision: str
    gate_reasons: list[str]

    regen_count: int
    revision_unchanged: bool
    human_feedback: str | None
    feedback_id: str | None
    approval: dict[str, Any] | None

    asset_ids: Annotated[list[str], operator.add]
    outbox_id: str | None
    errors: Annotated[list[str], operator.add]


class OnboardingWorkflowState(TypedDict, total=False):
    workflow_run_id: str
    client_id: str
    website_url: str | None
    founder_name: str | None
    founder_title: str | None
    founder_profile_text: str | None
    call_transcript: str | None
    target_audience: str | None
    services_offered: str | None
    campaign_goal: str | None
    tagline: str | None
    proof_points: list[str]
    banned_words: list[str]
    social_handles: dict[str, str]
    primary_color: str
    accent_color: str
    logo_url: str | None

    fetched_text: str
    brand_draft: dict[str, Any]
    profile_audit: dict[str, Any]
    campaign_plan: dict[str, Any]
    campaign_id: str | None
    chunks_indexed: int
    errors: Annotated[list[str], operator.add]


class LeadWorkflowState(TypedDict, total=False):
    workflow_run_id: str
    client_id: str
    campaign_id: str | None
    brand_profile: dict[str, Any]
    recent_posts: list[dict[str, Any]]
    candidates: list[dict[str, Any]]
    scored_leads: list[dict[str, Any]]
    outreach_assets: Annotated[list[dict[str, Any]], operator.add]
    gate_decision: str
    approval: dict[str, Any] | None
    errors: Annotated[list[str], operator.add]


class FeedbackWorkflowState(TypedDict, total=False):
    workflow_run_id: str
    client_id: str
    feedback_id: str
    raw_text: str
    asset_id: str | None
    campaign_id: str | None
    parsed: dict[str, Any]
    actions_taken: Annotated[list[str], operator.add]
    proposal_id: str | None
    errors: Annotated[list[str], operator.add]
