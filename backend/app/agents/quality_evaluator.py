import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.ai.harness import AgentHarness
from app.ai.prompts import load_prompt
from app.schemas.content import QualityEvaluation


class QualityEvaluatorAgent:
    """Layer 2 LLM quality & brand-safety evaluator grounded against retrieved KB."""

    def __init__(self, harness: AgentHarness | None = None):
        self.harness = harness or AgentHarness()

    async def evaluate(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        draft: dict,
        channel: str,
        brand_profile: dict,
        kb_chunks: list[dict],
        feedback_instruction: str | None = None,
    ) -> QualityEvaluation:
        sys_prompt, pv = load_prompt("quality_evaluator", "v1")
        prompt = (
            f"CHANNEL: {channel}\n"
            f"BRAND PROFILE:\n{brand_profile}\n\n"
            f"GROUNDING KB CHUNKS:\n{kb_chunks}\n\n"
            f"DRAFT TO EVALUATE:\n{draft}\n"
        )
        if feedback_instruction:
            prompt += f"\nVERIFY FEEDBACK ADDRESSED:\n{feedback_instruction}\n"

        return await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="quality_evaluator",
            prompt_version=pv,
            prompt=prompt,
            schema=QualityEvaluation,
            system_instruction=sys_prompt,
            tier="smart",
        )
