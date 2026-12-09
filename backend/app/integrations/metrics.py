import hashlib
from typing import Any


class MockMetricsSource:
    """Deterministic patterned metrics adapter so weekly Analyst discovers genuine client patterns."""

    mode = "MOCK"

    async def fetch_asset_metrics(self, *, client_slug: str, asset_id: str, hook_text: str) -> list[dict[str, Any]]:
        seed = int(hashlib.md5(f"{client_slug}:{asset_id}".encode()).hexdigest()[:6], 16)
        is_question = "?" in (hook_text or "")
        multiplier = 1.85 if is_question else 1.0
        impressions = int((900 + (seed % 1400)) * multiplier)
        clicks = int(impressions * (0.042 if is_question else 0.024))
        engagement_rate = round((clicks / max(1, impressions)) * 100.0, 2)
        leads = 1 if (is_question and seed % 3 == 0) else 0
        return [
            {"name": "impressions", "category": "vanity", "value": float(impressions)},
            {"name": "clicks", "category": "vanity", "value": float(clicks)},
            {"name": "engagement_rate", "category": "vanity", "value": float(engagement_rate)},
            {"name": "qualified_leads", "category": "outcome", "value": float(leads)},
        ]


metrics_source = MockMetricsSource()
