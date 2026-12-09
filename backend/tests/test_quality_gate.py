from app.schemas.content import QualityEvaluation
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
