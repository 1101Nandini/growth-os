import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.ai.harness import AgentHarness, wrap_untrusted
from app.ai.prompts import load_prompt
from app.schemas.brand import BrandProfileDraft, ProfileAudit


class BrandIntelligenceAgent:
    """Consolidated Brand Intelligence agent: onboarding analysis, voice/ICP extraction, profile audit."""

    def __init__(self, harness: AgentHarness | None = None):
        self.harness = harness or AgentHarness()

    async def analyze_sources(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        client_name: str,
        industry: str,
        website_text: str,
        founder_profile_text: str,
        call_transcript: str,
        target_audience: str,
        services_offered: str,
    ) -> BrandProfileDraft:
        sys_prompt, pv = load_prompt("brand_intelligence", "v1")
        prompt = (
            f"CLIENT NAME: {client_name}\n"
            f"INDUSTRY: {industry}\n"
            f"TARGET AUDIENCE: {target_audience}\n"
            f"SERVICES: {services_offered}\n\n"
            f"WEBSITE MATERIAL:\n{wrap_untrusted('website', website_text or 'Not supplied')}\n\n"
            f"FOUNDER PROFILE (PASTED):\n{wrap_untrusted('founder_profile', founder_profile_text or 'Not supplied')}\n\n"
            f"ONBOARDING CALL NOTES:\n{wrap_untrusted('call_transcript', call_transcript or 'Not supplied')}"
        )
        return await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="brand_intelligence",
            prompt_version=pv,
            prompt=prompt,
            schema=BrandProfileDraft,
            system_instruction=sys_prompt,
            tier="smart",
        )

    async def audit_profile(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        founder_profile_text: str,
        brand_draft: BrandProfileDraft,
    ) -> ProfileAudit:
        sys_prompt, pv = load_prompt("brand_intelligence", "v1")
        prompt = (
            f"Audit this founder profile against positioning '{brand_draft.positioning}'.\n"
            f"FOUNDER PROFILE:\n{wrap_untrusted('founder_profile', founder_profile_text or 'Minimal profile')}"
        )
        return await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="brand_intelligence",
            prompt_version=pv,
            prompt=prompt,
            schema=ProfileAudit,
            system_instruction=sys_prompt,
            tier="fast",
        )
