import json
import re
import uuid
from collections import Counter
from sqlalchemy.ext.asyncio import AsyncSession
from app.ai.harness import AgentHarness
from app.ai.prompts import load_prompt
from app.schemas.content import GroundedQualityEvaluation
from app.services.quality_gate import DeterministicCheckResult, run_deterministic_checks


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
        source_brief: str | None = None,
        feedback_instruction: str | None = None,
    ) -> tuple[DeterministicCheckResult, GroundedQualityEvaluation]:
        evidence = {
            f"proof_{i}": text for i, text in enumerate(brand_profile.get("proof_points") or [], 1)
        }
        evidence.update({
            f"kb_{i}": chunk["content"] for i, chunk in enumerate(kb_chunks, 1)
            if chunk.get("kind") in {"kb", "founder_note"} and chunk.get("content")
        })
        if source_brief and source_brief.strip():
            evidence["brief"] = source_brief

        extra_texts = [draft.get("title"), draft.get("call_to_action"), *draft.get("hashtags", [])]
        det = run_deterministic_checks(
            body=draft["body"],
            hooks=draft.get("hook_variants"),
            channel=channel,
            brand_profile=brand_profile,
            kb_texts=list(evidence.values()),
            extra_texts=[text for text in extra_texts if text],
        )
        statements = [
            part.strip()
            for text in [draft["body"], *draft.get("hook_variants", []), *extra_texts] if text
            for part in re.split(r"(?<=[.!?])\s+|\n+", text) if part.strip()
        ]
        numbered_statements = dict(enumerate(statements, 1))

        sys_prompt, pv = load_prompt("quality_evaluator", "v2")
        prompt = (
            f"CHANNEL: {channel}\n"
            f"BRAND PROFILE:\n{brand_profile}\n\n"
            f"FACTUAL EVIDENCE:\n{json.dumps(evidence, ensure_ascii=False)}\n\n"
            f"DRAFT STATEMENTS:\n{json.dumps(numbered_statements, ensure_ascii=False)}\n"
        )
        if feedback_instruction:
            prompt += f"\nVERIFY FEEDBACK ADDRESSED:\n{feedback_instruction}\n"

        result = await self.harness.invoke_structured(
            db=db,
            client_id=client_id,
            run_id=run_id,
            agent_name="quality_evaluator",
            prompt_version=pv,
            prompt=prompt,
            schema=GroundedQualityEvaluation,
            system_instruction=sys_prompt,
            tier="smart",
        )
        audit_issues = []
        counts = Counter(audit.statement_id for audit in result.statement_audits)
        if counts != Counter(numbered_statements.keys()):
            audit_issues.append("Factuality audit did not cover every draft statement exactly once.")
        for audit in result.statement_audits:
            statement = numbered_statements.get(audit.statement_id)
            if statement is None:
                continue
            if audit.assessment == "unsupported":
                audit_issues.append(f"Unsupported factual claim: {statement}")
            if audit.assessment == "supported":
                source = evidence.get(audit.source_id or "", "")
                quote = (audit.quote or "").strip()
                if not quote or quote not in source:
                    audit_issues.append(f"Missing or invalid evidence for factual claim: {statement}")

        if audit_issues or any(issue.code == "unsupported_numeric_claim" for issue in det.issues):
            result.factuality = 0
            result.risk_level = "critical"
            result.recommendation = "revise"
            # Numeric issues are already recorded in the deterministic checks.
            result.issues.extend(audit_issues)
        return det, result
