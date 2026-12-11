import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.ai.harness import AgentHarness
from app.ai.prompts import load_prompt
from app.models.asset import Asset, AssetVersion
from app.schemas.content import DraftOutput


class ContentCreatorAgent:
    """Generates LinkedIn posts, blogs, newsletters, and founder personal-brand posts with 2 hooks."""

    def __init__(self, harness: AgentHarness | None = None):
        self.harness = harness or AgentHarness()

    async def generate(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        service: str,
        asset_type: str,
        channel: str,
        brief: str,
        context: dict,
        feedback_instruction: str | None = None,
        gate_issues: list[str] | None = None,
        previous_body: str | None = None,
    ) -> tuple[DraftOutput, str]:
        sys_prompt, pv = load_prompt("content_creator", "v2")
        voice_mode = (
            "FOUNDER PERSONAL BRAND VOICE (first-person 'I', candid operator perspective)"
            if service == "personal_brand"
            else "COMPANY BRAND VOICE (authoritative, customer-centric)"
        )
        prompt = (
            f"SERVICE MODE: {voice_mode}\n"
            f"ASSET TYPE: {asset_type} | CHANNEL: {channel}\n"
            f"BRIEF / TOPIC:\n{brief}\n\n"
            f"BRAND PROFILE:\n{context.get('brand_profile')}\n\n"
            f"FOUNDER / KIT:\n{context.get('brand_kit')}\n\n"
            f"APPROVED EXEMPLARS & KB:\n{context.get('retrieved_knowledge')}\n\n"
            f"WEEKLY INSIGHTS:\n{context.get('insights')}\n"
        )
        if previous_body:
            prompt += f"\nPREVIOUS DRAFT TO REVISE:\n{previous_body}\n"
        if feedback_instruction:
            prompt += f"\nMANDATORY FEEDBACK TO ADDRESS:\n{feedback_instruction}\n"
        if gate_issues:
            prompt += f"\nPREVIOUS QUALITY GATE ISSUES TO FIX:\n{gate_issues}\n"

        draft = await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="content_creator",
            prompt_version=pv,
            prompt=prompt,
            schema=DraftOutput,
            system_instruction=sys_prompt,
            tier="smart",
        )
        return draft, pv


def revision_matches(draft: DraftOutput, asset: Asset, previous: AssetVersion) -> bool:
    def normalize(text: str | None) -> str:
        return " ".join((text or "").split())

    return (
        normalize(draft.title) == normalize(asset.title)
        and normalize(draft.body) == normalize(previous.body)
        and list(map(normalize, draft.hook_variants)) == list(map(normalize, previous.hook_variants))
        and normalize(draft.call_to_action) == normalize(previous.call_to_action)
        and draft.hashtags == previous.hashtags
    )
