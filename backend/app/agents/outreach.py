import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.ai.harness import AgentHarness, wrap_untrusted
from app.ai.prompts import load_prompt
from app.schemas.lead import OutreachSequence


class OutreachAgent:
    """Generates personalized email + follow-ups cross-referencing recent published founder posts."""

    def __init__(self, harness: AgentHarness | None = None):
        self.harness = harness or AgentHarness()

    async def generate_sequence(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        lead: dict,
        brand_profile: dict,
        recent_posts: list[dict],
    ) -> OutreachSequence:
        sys_prompt, pv = load_prompt("outreach", "v1")
        prompt = (
            f"PROSPECT: {lead.get('full_name')} ({lead.get('title')} at {lead.get('company')})\n"
            f"ENRICHMENT:\n{wrap_untrusted('lead_enrichment', str(lead.get('enrichment', {})))}\n\n"
            f"CLIENT POSITIONING: {brand_profile.get('positioning')}\n"
            f"BANNED WORDS: {brand_profile.get('banned_words')}\n"
            f"RECENT CLIENT THOUGHT LEADERSHIP (for cross-feed personalization):\n{recent_posts}"
        )
        return await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="outreach",
            prompt_version=pv,
            prompt=prompt,
            schema=OutreachSequence,
            system_instruction=sys_prompt,
            tier="smart",
        )
