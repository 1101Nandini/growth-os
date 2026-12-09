from typing import Any
from app.schemas.lead import FitSignals, LeadCandidate


def score_lead_deterministic(candidate: LeadCandidate, signals: FitSignals) -> tuple[int, dict[str, Any]]:
    """Deterministic explainable lead scoring (0-100) from LLM-extracted signals and data quality."""
    breakdown: dict[str, int] = {
        "role_match": 25 if signals.role_match else 0,
        "industry_match": 20 if signals.industry_match else 0,
        "company_size_fit": 15 if signals.size_in_range else 0,
        "buying_trigger": 15 if signals.buying_trigger_present else 0,
        "pain_alignment": min(15, int(round(signals.pain_point_alignment * 1.5))),
        "email_verified": 10 if (candidate.email and candidate.enrichment_confidence >= 0.7) else 0,
    }
    total = min(100, sum(breakdown.values()))
    return total, breakdown
