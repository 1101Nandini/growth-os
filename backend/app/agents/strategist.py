import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.ai.harness import AgentHarness
from app.ai.prompts import load_prompt
from app.schemas.campaign import CampaignPlan


class StrategistAgent:
    """Owns campaign strategy, KPI definition, content calendars, and campaign-level replanning."""

    def __init__(self, harness: AgentHarness | None = None):
        self.harness = harness or AgentHarness()

    async def create_campaign_plan(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        service: str,
        goal: str,
        brand_profile: dict,
        insights: list[dict] | None = None,
        required_outcome: str | None = None,
    ) -> CampaignPlan:
        sys_prompt, pv = load_prompt("strategist", "v1")
        prompt = (
            f"SERVICE: {service}\n"
            f"GOAL: {goal}\n"
            f"BRAND POSITIONING: {brand_profile.get('positioning')}\n"
            f"CONTENT PILLARS: {brand_profile.get('content_pillars')}\n"
            f"ICP: {brand_profile.get('icp')}\n"
            f"ACTIVE INSIGHTS: {insights or []}\n\n"
            "Produce a 30-day CampaignPlan with measurable outcome KPIs and at least 2 content_slots."
        )
        if required_outcome:
            prompt += f" Include an outcome KPI with the exact metric key {required_outcome} for qualified lead replies."
        return await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="strategist",
            prompt_version=pv,
            prompt=prompt,
            schema=CampaignPlan,
            system_instruction=sys_prompt,
            tier="smart",
        )

    async def replan(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        service: str,
        goal: str,
        brand_profile: dict,
        campaign_instruction: str,
        insights: list[dict] | None = None,
    ) -> CampaignPlan:
        sys_prompt, pv = load_prompt("strategist", "v1")
        prompt = (
            f"REPLAN REQUEST FOR CAMPAIGN ONLY (do not alter global brand rules).\n"
            f"SERVICE: {service}\n"
            f"GOAL: {goal}\n"
            f"CLIENT DIRECTION: {campaign_instruction}\n"
            f"BRAND PILLARS: {brand_profile.get('content_pillars')}\n"
            f"ACTIVE INSIGHTS: {insights or []}"
        )
        return await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="strategist",
            prompt_version=pv,
            prompt=prompt,
            schema=CampaignPlan,
            system_instruction=sys_prompt,
            tier="smart",
        )
