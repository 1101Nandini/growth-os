from typing import Any

_MOCK_COMPANIES: list[dict[str, Any]] = [
    {
        "company": "Northstar Logistics",
        "domain": "northstarlogistics.io",
        "industry": "Supply Chain & Logistics",
        "company_size": 140,
        "news": "Raised $18M Series B to modernize cross-border freight settlement.",
    },
    {
        "company": "Harbor Health Systems",
        "domain": "harborhealth.co",
        "industry": "Healthcare SaaS",
        "company_size": 85,
        "news": "Launched multi-clinic billing suite across 40 practices.",
    },
    {
        "company": "BrightSmile Partners",
        "domain": "brightsmilepartners.com",
        "industry": "Dental Care",
        "company_size": 65,
        "news": "Opening 3 new implant specialty centers in Austin.",
    },
    {
        "company": "Veridian Commerce",
        "domain": "veridiancommerce.com",
        "industry": "D2C Consumer",
        "company_size": 52,
        "news": "Expanded clean skincare retail footprint into 120 boutiques.",
    },
    {
        "company": "Tiny Retail Co",
        "domain": "tinyretail.example",
        "industry": "Local Retail",
        "company_size": 8,
        "news": "",
    },
]

_MOCK_PEOPLE: dict[str, dict[str, Any]] = {
    "northstarlogistics.io": {
        "full_name": "Maya Lin",
        "title": "VP of Finance",
        "email": "maya.lin@northstarlogistics.io",
        "confidence": 0.92,
        "summary": "Leading treasury & automated vendor payouts across 4 hubs.",
    },
    "harborhealth.co": {
        "full_name": "David Okafor",
        "title": "Head of Revenue Operations",
        "email": "d.okafor@harborhealth.co",
        "confidence": 0.88,
        "summary": "Scaling outbound systems and clinic onboarding workflows.",
    },
    "brightsmilepartners.com": {
        "full_name": "Dr. Elena Morales",
        "title": "Managing Partner",
        "email": "elena@brightsmilepartners.com",
        "confidence": 0.90,
        "summary": "Oversees patient acquisition for 6 dental practices.",
    },
    "veridiancommerce.com": {
        "full_name": "Chloe Bennett",
        "title": "VP of Brand & Retention",
        "email": "chloe@veridiancommerce.com",
        "confidence": 0.85,
        "summary": "Owns lifecycle email and influencer partnerships.",
    },
    "tinyretail.example": {
        "full_name": "Samira Patel",
        "title": "Operations Coordinator",
        "email": None,
        "confidence": 0.35,
        "summary": "Small storefront without verified work email.",
    },
}


class MockEnrichmentProvider:
    mode = "MOCK"

    async def search_companies(self, industry: str | None = None, limit: int = 4) -> list[dict[str, Any]]:
        if industry:
            matched = [c for c in _MOCK_COMPANIES if industry.lower() in c["industry"].lower()]
            if matched:
                return matched[:limit]
        return _MOCK_COMPANIES[:limit]

    async def search_people(self, domain: str) -> list[dict[str, Any]]:
        person = _MOCK_PEOPLE.get(domain)
        return [person] if person else []

    async def get_company_news(self, domain: str) -> str:
        for c in _MOCK_COMPANIES:
            if c["domain"] == domain:
                return c["news"]
        return ""

    async def enrich_person(self, domain: str, full_name: str) -> dict[str, Any]:
        return _MOCK_PEOPLE.get(domain, {"full_name": full_name, "email": None, "confidence": 0.4})


enrichment_provider = MockEnrichmentProvider()
