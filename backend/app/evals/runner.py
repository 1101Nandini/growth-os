import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
import yaml
from app.ai.mock import MockProvider
from app.ai.prompts import load_prompt
from app.schemas.feedback import ParsedFeedback
from app.schemas.lead import ReplyClassification
from app.services.quality_gate import run_deterministic_checks

EVALS_DIR = Path(__file__).resolve().parent
GOLDEN_DIR = EVALS_DIR / "golden"
RESULTS_DIR = EVALS_DIR / "results"


async def run_all_evals(*, agent_filter: str | None = None, use_live: bool = False) -> dict:
    from app.ai.gemini import GeminiProvider
    from app.config import settings

    provider = GeminiProvider() if (use_live and settings.gemini_api_key) else MockProvider()
    suites: list[dict] = []

    if agent_filter in (None, "quality_gate"):
        cases = yaml.safe_load((GOLDEN_DIR / "quality_gate.yaml").read_text(encoding="utf-8"))
        passed = 0
        details = []
        for c in cases:
            res = run_deterministic_checks(
                body=c["body"],
                hooks=c.get("hooks"),
                channel=c["channel"],
                brand_profile=c["brand_profile"],
            )
            ok = res.has_critical == c["expect_has_critical"]
            passed += int(ok)
            details.append({"case": c["name"], "passed": ok, "has_critical": res.has_critical})
        suites.append({"suite": "quality_gate", "total": len(cases), "passed": passed, "details": details})

    if agent_filter in (None, "feedback_parser"):
        cases = yaml.safe_load((GOLDEN_DIR / "feedback_parser.yaml").read_text(encoding="utf-8"))
        sys_p, pv = load_prompt("feedback_insights", "v1")
        passed = 0
        details = []
        for c in cases:
            resp = await provider.generate_structured(
                prompt=f"Classify feedback:\n{c['raw_text']}",
                schema=ParsedFeedback,
                system_instruction=sys_p,
            )
            parsed: ParsedFeedback = resp.parsed
            ok = (parsed.primary_level == c["expect_level"]) and (
                bool(parsed.brand_rule_candidate) == c["expect_brand_candidate"]
            )
            passed += int(ok)
            details.append({"case": c["name"], "passed": ok, "level": parsed.primary_level, "prompt_version": pv})
        suites.append({"suite": "feedback_parser", "total": len(cases), "passed": passed, "details": details})

    if agent_filter in (None, "reply_classifier"):
        cases = yaml.safe_load((GOLDEN_DIR / "reply_classifier.yaml").read_text(encoding="utf-8"))
        sys_p, pv = load_prompt("feedback_insights", "v1")
        passed = 0
        details = []
        for c in cases:
            resp = await provider.generate_structured(
                prompt=f"Classify reply:\n{c['body']}",
                schema=ReplyClassification,
                system_instruction=sys_p,
            )
            cls: ReplyClassification = resp.parsed
            ok = cls.classification == c["expect_class"]
            passed += int(ok)
            details.append({"case": c["name"], "passed": ok, "classification": cls.classification, "prompt_version": pv})
        suites.append({"suite": "reply_classifier", "total": len(cases), "passed": passed, "details": details})

    total_cases = sum(s["total"] for s in suites)
    total_passed = sum(s["passed"] for s in suites)
    report = {
        "run_id": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "provider": provider.provider_name,
        "total": total_cases,
        "passed": total_passed,
        "pass_rate": round((total_passed / max(1, total_cases)) * 100.0, 1),
        "suites": suites,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "latest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
