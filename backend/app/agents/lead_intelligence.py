import uuid
from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession
from app.ai.harness import AgentHarness, wrap_untrusted
from app.ai.prompts import load_prompt
from app.ai.tools import tool_registry
from app.schemas.lead import FitSignals, LeadCandidate


class LeadIntelligenceAgent:
    """Discovers prospects via allowlisted ToolRegistry tools, enriches them, and extracts ICP fit signals."""

    def __init__(self, harness: AgentHarness | None = None):
        self.harness = harness or AgentHarness()

    async def research_and_enrich(
        self,
        *,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        industry: str | None,
        limit: int = 3,
    ) -> list[LeadCandidate]:
        companies: list[dict[str, Any]] = await tool_registry.execute(
            agent_name="lead_intelligence",
            tool_name="search_companies",
            client_id=client_id,
            run_id=run_id,
            industry=industry,
            limit=limit,
        )
        candidates: list[LeadCandidate] = []
        for comp in companies:
            domain = comp["domain"]
            people = await tool_registry.execute(
                agent_name="lead_intelligence",
                tool_name="search_people",
                client_id=client_id,
                run_id=run_id,
                domain=domain,
            )
            news = await tool_registry.execute(
                agent_name="lead_intelligence",
                tool_name="get_company_news",
                client_id=client_id,
                run_id=run_id,
                domain=domain,
            )
            if not people:
                continue
            p = people[0]
            enriched = await tool_registry.execute(
                agent_name="lead_intelligence",
                tool_name="enrich_person",
                client_id=client_id,
                run_id=run_id,
                domain=domain,
                full_name=p["full_name"],
            )
            candidates.append(
                LeadCandidate(
                    full_name=p["full_name"],
                    title=p["title"],
                    company=comp["company"],
                    company_domain=domain,
                    email=enriched.get("email"),
                    industry=comp["industry"],
                    company_size=int(comp.get("company_size", 50)),
                    enrichment_summary=enriched.get("summary", ""),
                    recent_news=news,
                    enrichment_confidence=float(enriched.get("confidence", 0.7)),
                )
            )
        return candidates

    async def extract_fit_signals(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        candidate: LeadCandidate,
        brand_profile: dict,
    ) -> FitSignals:
        sys_prompt, pv = load_prompt("lead_intelligence", "v1")
        prospect_blob = (
            f"Name: {candidate.full_name}\nTitle: {candidate.title}\nCompany: {candidate.company}\n"
            f"Industry: {candidate.industry}\ncompany_size: {candidate.company_size}\n"
            f"Summary: {candidate.enrichment_summary}\nNews: {candidate.recent_news}"
        )
        prompt = (
            f"CLIENT ICP: {brand_profile.get('icp')}\n"
            f"CLIENT OFFER: {brand_profile.get('offer')}\n\n"
            f"PROSPECT DATA:\n{wrap_untrusted('enrichment', prospect_blob)}"
        )
        return await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="lead_intelligence",
            prompt_version=pv,
            prompt=prompt,
            schema=FitSignals,
            system_instruction=sys_prompt,
            tier="fast",
        )
