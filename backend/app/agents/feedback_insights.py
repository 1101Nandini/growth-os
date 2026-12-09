import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.ai.harness import AgentHarness, wrap_untrusted
from app.ai.prompts import load_prompt
from app.schemas.feedback import InsightSet, ParsedFeedback
from app.schemas.lead import ReplyClassification


class FeedbackInsightsAgent:
    """Handles feedback scope parsing, inbound lead reply classification, and SQL-grounded insight interpretation."""

    def __init__(self, harness: AgentHarness | None = None):
        self.harness = harness or AgentHarness()

    async def parse_feedback(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        raw_text: str,
    ) -> ParsedFeedback:
        sys_prompt, pv = load_prompt("feedback_insights", "v1")
        prompt = (
            "Classify this client/operator feedback. Distinguish asset-level rewrites, "
            "single-campaign shifts, and standing brand-rule candidates.\n\n"
            f"FEEDBACK:\n{wrap_untrusted('feedback', raw_text)}"
        )
        return await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="feedback_insights",
            prompt_version=pv,
            prompt=prompt,
            schema=ParsedFeedback,
            system_instruction=sys_prompt,
            tier="fast",
        )

    async def classify_reply(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        reply_text: str,
    ) -> ReplyClassification:
        sys_prompt, pv = load_prompt("feedback_insights", "v1")
        prompt = (
            "Classify this inbound prospect reply into positive, objection, not_now, unsubscribe, or ooo.\n\n"
            f"INBOUND REPLY:\n{wrap_untrusted('reply', reply_text)}"
        )
        return await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="feedback_insights",
            prompt_version=pv,
            prompt=prompt,
            schema=ReplyClassification,
            system_instruction=sys_prompt,
            tier="fast",
        )

    async def derive_insights(
        self,
        *,
        db: AsyncSession,
        client_id: uuid.UUID,
        run_id: uuid.UUID | None,
        precomputed_stats: dict,
    ) -> InsightSet:
        sys_prompt, pv = load_prompt("feedback_insights", "v1")
        prompt = (
            "Interpret these SQL-computed performance statistics into actionable insights. "
            "Do not invent any numbers not present below.\n\n"
            f"PRECOMPUTED STATS:\n{precomputed_stats}"
        )
        return await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="feedback_insights",
            prompt_version=pv,
            prompt=prompt,
            schema=InsightSet,
            system_instruction=sys_prompt,
            tier="fast",
        )
