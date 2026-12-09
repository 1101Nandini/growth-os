from typing import Literal
from pydantic import BaseModel, Field
from app.schemas.content import QualityEvaluation
from app.services.quality_gate import DeterministicCheckResult

GateAction = Literal["auto_approve", "regenerate", "human_review", "reject"]


class PolicyDecision(BaseModel):
    action: GateAction
    reasons: list[str] = Field(default_factory=list)


def decide_policy(
    *,
    autonomy_policy: str,
    det_result: DeterministicCheckResult,
    llm_eval: QualityEvaluation,
    regen_count: int = 0,
    max_regens: int = 2,
    high_threshold: int = 85,
    low_threshold: int = 70,
) -> PolicyDecision:
    """Layer 3 Policy Engine.

    Invariant: A critical deterministic or LLM safety failure can NEVER be overridden by a high score.
    """
    reasons: list[str] = [i.message for i in det_result.issues] + list(llm_eval.issues)

    # Critical safety override invariant
    if det_result.has_critical or llm_eval.risk_level == "critical":
        if regen_count < max_regens:
            return PolicyDecision(
                action="regenerate",
                reasons=reasons or ["Critical safety/factuality check failed; triggering automatic rewrite."],
            )
        return PolicyDecision(
            action="human_review",
            reasons=reasons or ["Critical safety failure after max auto-regenerations; escalated to operator."],
        )

    if llm_eval.recommendation == "reject":
        return PolicyDecision(action="human_review", reasons=reasons or ["Evaluator flagged draft for human review."])

    if not llm_eval.feedback_addressed:
        if regen_count < max_regens:
            return PolicyDecision(action="regenerate", reasons=reasons or ["Draft did not fully address feedback."])
        return PolicyDecision(action="human_review", reasons=reasons or ["Feedback not satisfied; escalated."])

    major_issues = any(i.severity == "major" for i in det_result.issues)
    min_score = min(llm_eval.score, llm_eval.factuality, llm_eval.voice_match)

    if autonomy_policy == "full_review":
        return PolicyDecision(
            action="human_review",
            reasons=reasons or ["Client policy is full_review; human sign-off required."],
        )

    if autonomy_policy == "review_by_exception":
        if not major_issues and min_score >= high_threshold and llm_eval.recommendation == "approve":
            return PolicyDecision(action="auto_approve", reasons=["Passed all deterministic checks and high quality threshold."])
        if min_score < low_threshold and regen_count < max_regens:
            return PolicyDecision(action="regenerate", reasons=reasons or ["Below low quality threshold; auto-regenerating."])
        return PolicyDecision(
            action="human_review",
            reasons=reasons or [f"Score {min_score} or major checks require exception review."],
        )

    # autopilot
    if not major_issues and min_score >= low_threshold and llm_eval.risk_level in {"low", "medium"}:
        return PolicyDecision(action="auto_approve", reasons=["Autopilot approved: zero critical/major failures and score above floor."])

    if regen_count < max_regens:
        return PolicyDecision(action="regenerate", reasons=reasons or ["Autopilot regenerating to resolve quality issues."])
    return PolicyDecision(action="human_review", reasons=reasons or ["Escalated to human review after max retries."])
