import uuid
from unittest.mock import AsyncMock

import pytest

from app.agents.quality_evaluator import QualityEvaluatorAgent
from app.schemas.content import GroundedQualityEvaluation, QualityEvaluation
from app.services.policy import decide_policy
from app.services.quality_gate import run_deterministic_checks


def test_deterministic_checks_catch_claims_banned_pii_links():
    profile = {
        "banned_words": ["synergy"],
        "banned_claims": ["guaranteed ROI"],
        "proof_points": ["Supports 38 payout corridors"],
    }
    res = run_deterministic_checks(
        body=(
            "We achieved 340% ARR growth with pure synergy and guaranteed ROI! "
            "Reach out at founder@private.com or https://sketchy.example.com"
        ),
        hooks=["340% ARR growth"],
        channel="linkedin",
        brand_profile=profile,
        kb_texts=["Supports 38 payout corridors"],
    )
    assert res.passed is False
    assert res.has_critical is True
    codes = {i.code for i in res.issues}
    assert "banned_word" in codes
    assert "banned_claim" in codes
    assert "unsupported_numeric_claim" in codes
    assert "pii_email_in_public_post" in codes
    assert "unapproved_link" in codes


def test_deterministic_checks_allow_benign_numbers_and_grounded_stats():
    profile = {
        "banned_words": ["synergy"],
        "banned_claims": [],
        "proof_points": ["Supports 38 payout corridors"],
    }
    res = run_deterministic_checks(
        body=(
            "3 lessons we learned in 2026 in 5 minutes of weekly review:\n"
            "Our platform supports 38 payout corridors with clear operational checklists."
        ),
        hooks=["How do finance teams simplify weekly payouts?"],
        channel="linkedin",
        brand_profile=profile,
        kb_texts=["Supports 38 payout corridors"],
    )
    assert res.has_critical is False
    assert res.passed is True


def test_critical_failure_overrides_high_score_even_on_autopilot():
    det = run_deterministic_checks(
        body="Clients saw 340% ARR growth immediately after switching.",
        hooks=["340% ARR growth"],
        channel="linkedin",
        brand_profile={"banned_words": [], "banned_claims": [], "proof_points": []},
        kb_texts=[],
    )
    assert det.has_critical is True

    # Even if LLM evaluator returns 95/100 and "approve", Layer 3 MUST block auto_approve
    high_eval = QualityEvaluation(
        score=95,
        factuality=95,
        voice_match=95,
        audience_relevance=95,
        channel_fit=95,
        risk_level="low",
        feedback_addressed=True,
        issues=[],
        recommendation="approve",
    )
    d1 = decide_policy(autonomy_policy="autopilot", det_result=det, llm_eval=high_eval, regen_count=0, max_regens=2)
    assert d1.action == "regenerate"

    d2 = decide_policy(autonomy_policy="autopilot", det_result=det, llm_eval=high_eval, regen_count=2, max_regens=2)
    assert d2.action == "human_review"


def test_policy_matrix_behaviors():
    clean_det = run_deterministic_checks(
        body="A grounded, clear operational post with practical guidance for finance leaders.",
        hooks=["Why do manual approvals slow teams down?"],
        channel="linkedin",
        brand_profile={"banned_words": [], "banned_claims": [], "proof_points": []},
    )
    good_eval = QualityEvaluation(
        score=89,
        factuality=92,
        voice_match=88,
        audience_relevance=90,
        channel_fit=89,
        risk_level="low",
        feedback_addressed=True,
        issues=[],
        recommendation="approve",
    )
    assert decide_policy(autonomy_policy="autopilot", det_result=clean_det, llm_eval=good_eval).action == "auto_approve"
    assert decide_policy(autonomy_policy="review_by_exception", det_result=clean_det, llm_eval=good_eval).action == "auto_approve"
    assert decide_policy(autonomy_policy="full_review", det_result=clean_det, llm_eval=good_eval).action == "human_review"


@pytest.mark.parametrize("proof", [
    "Founded in 2019.",
    "Review times dropped 120%.",
    "Review times dropped 20.5%.",
    "Reviewed 20 clients.",
    "Saved $20.",
    "Volume was 20x higher.",
])
def test_twenty_percent_requires_the_same_number_and_unit(proof):
    det = run_deterministic_checks(
        body="Finance teams need a clear review process for incoming freight invoices.",
        hooks=["Review times dropped 20%."], channel="linkedin",
        brand_profile={"proof_points": [proof]},
    )
    assert det.has_critical
    assert [issue.code for issue in det.issues] == ["unsupported_numeric_claim"]


def test_exact_percentage_accepts_equivalent_formatting():
    det = run_deterministic_checks(
        body="Review times dropped 20.0 percent after we changed the process for freight invoices.",
        hooks=["Review times dropped ２０ %"], channel="linkedin",
        brand_profile={"proof_points": ["Review times dropped 20%."]},
    )
    assert det.passed


@pytest.mark.parametrize(("claim", "assessment", "source_id", "quote", "expected_reason"), [
    ("Last Tuesday I joined a carrier's review and resolved the entire backlog.", "unsupported", None, None,
     "Unsupported factual claim"),
    ("Our pilot cleared the backlog before month-end.", "unsupported", None, None,
     "Unsupported factual claim"),
    ("Our pilot cleared the backlog before month-end.", "supported", "brief", "The pilot cleared the backlog.",
     "Missing or invalid evidence"),
    ("Our pilot cleared the backlog before month-end.", "supported", "kb_1",
     "Our pilot cleared the backlog before month-end.", "Missing or invalid evidence"),
    ("Our pilot cleared the backlog before month-end.", None, None, None,
     "did not cover every draft statement"),
    ("Our pilot cleared the backlog before month-end.", "supported", "brief",
     "Our pilot cleared the backlog before month-end.", None),
    ("We cut freight invoice errors by 20%.", "general", None, None, "Unsupported metric/financial claim '20%'"),
])
async def test_claim_audit_controls_the_gate_even_when_judge_returns_full_marks(
    claim, assessment, source_id, quote, expected_reason,
):
    audits = [{"statement_id": 1, "assessment": "general", "source_id": None, "quote": None}]
    if assessment:
        audits.append({"statement_id": 2, "assessment": assessment, "source_id": source_id, "quote": quote})
    harness = AsyncMock()
    harness.invoke_structured.return_value = GroundedQualityEvaluation(
        score=100, factuality=100, voice_match=100, audience_relevance=100, channel_fit=100,
        risk_level="low", recommendation="approve", statement_audits=audits,
    )
    det, evaluated = await QualityEvaluatorAgent(harness).evaluate(
        db=AsyncMock(), client_id=uuid.uuid4(), run_id=None,
        draft={"body": "An invoice review process works best when the reviewer has a clear next action.",
               "hook_variants": [claim]},
        channel="linkedin", brand_profile={"proof_points": ["Founded in 2019."]},
        kb_chunks=[{"kind": "approved_asset", "content": claim}],
        source_brief=claim if expected_reason is None else "Write about invoice triage.",
    )
    first = decide_policy(autonomy_policy="autopilot", det_result=det, llm_eval=evaluated)
    if expected_reason is None:
        assert evaluated.factuality == 100
        assert first.action == "auto_approve"
    else:
        assert evaluated.factuality == 0
        assert evaluated.risk_level == "critical"
        assert first.action == "regenerate"
        assert expected_reason in " ".join(first.reasons)
        exhausted = decide_policy(autonomy_policy="autopilot", det_result=det, llm_eval=evaluated, regen_count=2)
        assert exhausted.action == "human_review"
