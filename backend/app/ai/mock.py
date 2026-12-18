import json
import re
import time
from typing import TypeVar
from pydantic import BaseModel
from app.ai.provider import LLMResponse
from app.schemas.brand import BrandProfileDraft, ProfileAudit
from app.schemas.campaign import CampaignPlan, ContentSlot, KPIItem
from app.schemas.content import DraftOutput, GroundedQualityEvaluation, StatementAudit
from app.schemas.feedback import InsightCandidate, InsightSet, ParsedFeedback
from app.schemas.lead import FitSignals, LeadCandidate, LeadResearchResult, OutreachSequence, ReplyClassification

T = TypeVar("T", bound=BaseModel)


class MockProvider:
    """Deterministic, schema-valid offline AI provider for zero-key evaluation and tests."""

    provider_name = "mock"

    async def generate_structured(
        self,
        *,
        prompt: str,
        schema: type[T],
        system_instruction: str | None = None,
        model: str | None = None,
        timeout_s: float = 45.0,
    ) -> LLMResponse:
        t0 = time.perf_counter()
        target_model = "mock-fast" if (model and "lite" in model) else "mock-smart"
        parsed = self._build_for_schema(schema, prompt)
        raw_text = parsed.model_dump_json()
        in_tokens = max(120, len(prompt) // 4)
        out_tokens = max(80, len(raw_text) // 4)
        latency_ms = max(12, int((time.perf_counter() - t0) * 1000))
        return LLMResponse(
            parsed=parsed,
            raw_text=raw_text,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            model=target_model,
            provider=self.provider_name,
            latency_ms=latency_ms,
        )

    def _build_for_schema(self, schema: type[T], prompt: str) -> T:
        name = schema.__name__
        lower = prompt.lower()

        if name == "BrandProfileDraft":
            company = _extract_between(prompt, "CLIENT NAME:", "\n") or "Growth Client"
            industry = _extract_between(prompt, "INDUSTRY:", "\n") or "B2B Services"
            audience = _extract_between(prompt, "TARGET AUDIENCE:", "\n") or "Founders and VP Operations"
            services = _extract_between(prompt, "SERVICES:", "\n") or "Advisory and automated workflow platform"
            return schema.model_validate(
                BrandProfileDraft(
                    voice_rules=[
                        "Lead with concrete operational problems, never hype",
                        "Write short, punchy paragraphs suitable for mobile reading",
                        "Back every claim with verified client evidence or clear logic",
                        "End with a low-friction question rather than a hard pitch",
                    ],
                    tone="clear, practical, authoritative",
                    banned_words=["synergy", "revolutionary", "10x guaranteed", "game-changer"],
                    banned_claims=["guaranteed ROI", "number one in the world"],
                    icp_roles=["Founder", "CEO", "VP Operations", "Head of Finance"],
                    icp_industries=[industry],
                    icp_pain_points=[
                        "Manual bottlenecks slowing down weekly execution",
                        "Inconsistent inbound pipeline and low reply rates",
                    ],
                    offer=services,
                    positioning=f"{company} helps {audience} eliminate operational drag without adding headcount.",
                    proof_points=[
                        "Built specifically for busy teams who want reliable weekly execution",
                        "Structured onboarding and transparent milestone tracking",
                    ],
                    content_pillars=[
                        "Operational Lessons & Teardowns",
                        "Founder Decision Frameworks",
                        "Buyer Myths & Proof",
                    ],
                    tagline=f"{company} — Practical growth systems for {industry}",
                ).model_dump()
            )

        if name == "ProfileAudit":
            return schema.model_validate(
                ProfileAudit(
                    headline_suggestion="Helping operators turn manual growth tasks into reliable weekly systems",
                    about_summary="Practical playbooks, transparent benchmarks, and lessons from building in public.",
                    gaps=["Headline focuses on title instead of buyer outcome", "Pinned post lacks clear proof point"],
                    quick_wins=["Add 1 concrete case study summary to Featured section", "Clarify target buyer in headline"],
                ).model_dump()
            )

        if name == "CampaignPlan":
            service = _extract_between(prompt, "SERVICE:", "\n") or "content"
            goal = _extract_between(prompt, "GOAL:", "\n") or "Generate qualified pipeline and authority"
            return schema.model_validate(
                CampaignPlan(
                    name="30-Day Authority & Pipeline Sprint",
                    service=service if service in {"content", "personal_brand", "lead_gen"} else "content",
                    objective=goal,
                    target_audience="Decision-makers seeking measurable operational improvement",
                    content_pillars=["Operational Teardowns", "Framework Deep Dives", "Objection Busting"],
                    channels=["linkedin", "newsletter"],
                    timeline_days=30,
                    kpis=[
                        KPIItem(metric="qualified_leads", target=12.0, baseline=4.0, category="outcome"),
                        KPIItem(metric="meetings_booked", target=6.0, baseline=2.0, category="outcome"),
                        KPIItem(metric="impressions", target=18000.0, baseline=7500.0, category="vanity"),
                    ],
                    content_slots=[
                        ContentSlot(
                            slot_key="week1_slot1",
                            channel="linkedin",
                            asset_type="linkedin_post",
                            pillar="Operational Teardowns",
                            topic="Why most teams stall when scaling outbound and content together",
                            hook_angle="question",
                            target_audience="Founders & Ops Leaders",
                        ),
                        ContentSlot(
                            slot_key="week1_slot2",
                            channel="linkedin",
                            asset_type="linkedin_post",
                            pillar="Objection Busting",
                            topic="How to keep founder voice authentic without spending 5 hours writing",
                            hook_angle="contrarian",
                            target_audience="Busy Executives",
                        ),
                    ],
                ).model_dump()
            )

        if name == "DraftOutput":
            if "__trigger_unsupported_claim__" in lower and "mandatory feedback to address:" not in lower:
                return schema.model_validate(
                    DraftOutput(
                        title="Why our clients achieve 340% ARR growth in 90 days",
                        hook_variants=[
                            "We helped customers hit 340% ARR growth and $2.4M pipeline in 90 days 🚀",
                            "Stop guessing your growth strategy — guarantee 340% ARR growth today!",
                        ],
                        body=(
                            "Most teams struggle with inconsistent execution 🚀.\n\n"
                            "Our framework delivered 340% ARR growth and $2.4M in net-new pipeline "
                            "for clients last quarter alone. Click here https://unapproved-promo.example.com/offer "
                            "to unlock guaranteed wins."
                        ),
                        call_to_action="DM 'GROW' to claim your spot!",
                        hashtags=["#Growth", "#B2B"],
                    ).model_dump()
                )

            feedback = (_extract_between(prompt, "MANDATORY FEEDBACK TO ADDRESS:", "\n") or "").lower()
            intent = feedback or lower
            educational = "educational" in intent or "too promotional" in intent
            no_emojis = bool(re.search(r"\b(?:no|never|avoid|remove|without|strip)\b[^.!?\n]{0,40}\bemoji(?:e?s)?\b", intent))
            more_emojis = bool(re.search(r"\b(?:add|use|include|more)\b[^.!?\n]{0,24}\bemoji(?:e?s)?\b", feedback)) and not no_emojis
            shorter = bool(re.search(r"\b(?:shorter|concise|tighten|brief)\b", feedback))
            emoji = "" if no_emojis else " ✨"
            if educational:
                body = (
                    "Three practical checks to run before any founder post goes live:\n\n"
                    "1. Ground every metric in a verified case note rather than broad industry averages.\n"
                    "2. Remove generic superlatives so the reader hears a real operator, not a brochure.\n"
                    "3. Tie the takeaway to one specific decision your buyer faces this week.\n\n"
                    "Consistency compounds when quality rules run ahead of publishing, not after."
                )
                hooks = [
                    "How do busy founders publish weekly without sounding like a generic agency?",
                    "A simple 3-step editorial check that prevents off-voice posts before scheduling:",
                ]
                cta = "Which step in your content review takes the most time today?"
            else:
                body = (
                    f"Most growth teams fail for an unglamorous reason: no shared memory between strategy and execution{emoji}.\n\n"
                    "When content, founder notes, and buyer objections live in separate spreadsheets, "
                    "every weekly post starts from zero.\n\n"
                    "Unifying voice rules, verified proof points, and real prospect questions turns weekly output "
                    "into a compounding asset instead of a recurring fire drill."
                )
                hooks = [
                    "Why does founder content drift off-voice after week three?",
                    "The quiet bottleneck behind inconsistent B2B pipeline:",
                ]
                cta = "How are you capturing customer objections for your content calendar?"
            title = "Operationalizing Founder Voice & Content Quality"
            if "channel: blog" in lower:
                title = "A Practical Guide to Building a Weekly Content Workflow"
                body += (
                    "\n\nStart with a shared brief\n"
                    "Put the audience, angle, voice rules, and approved proof in a single brief. "
                    "Link each case example to its source so an editor can verify it without chasing the founder.\n\n"
                    "Close the loop\n"
                    "Capture objections from sales replies and add the recurring ones to the content calendar. "
                    "After publishing, compare qualified responses across topics and use them to plan the next article."
                )
                hooks = ["A practical weekly workflow for shipping grounded content", "From audience research to an approved article"]
            elif "service mode: founder personal brand voice" in lower and not educational:
                title = "How I'd Build a Founder Content Process"
                hooks = ["What would I do instead of starting with a blank page?", "A founder post can start with one question."]
                body = (
                    "My advice for a founder staring at a blank page is to start with a buyer question.\n\n"
                    "Keep a short list of questions and notes from the conversations.\n\n"
                    "When it's time to write, pick one decision your reader faces and share a useful next step."
                )
            if feedback and not educational and not more_emojis and not no_emojis:
                body = (
                    "Start with one buyer question and turn it into a practical answer. "
                    "Pair that answer with one approved example, then ask the reader what they would try first."
                    if shorter else
                    "A useful founder post starts with a question your audience already asks.\n\n"
                    "Write down the decision behind that question and use a concrete example to walk the reader through it. "
                    "End with one action they can take this week.\n\n"
                    "Keep the brief and the published piece together so the next post builds on what readers found useful."
                )
                hooks = ["Start your next post with a buyer question", "One way to make a founder post more useful"]
            if more_emojis:
                body = body.replace("\n\n", "\n\n💡 ", 1).rstrip() + " 🚀"
            return schema.model_validate(
                DraftOutput(
                    title=title,
                    hook_variants=hooks,
                    body=body,
                    call_to_action=cta,
                    hashtags=["#FounderLedGrowth", "#B2BMarketing", "#Operations"],
                ).model_dump()
            )

        if name == "GroundedQualityEvaluation":
            statements = json.loads(_extract_between(prompt, "DRAFT STATEMENTS:", "\n") or "{}")
            issues: list[str] = []
            score = 89
            factuality = 92
            risk = "low"
            rec = "approve"
            feedback_ok = True
            if "340%" in prompt or "unapproved-promo" in lower:
                issues.append("Contains unverified revenue/ARR percentage claims not grounded in proof points.")
                score = 62
                factuality = 35
                risk = "critical"
                rec = "revise"
            if "too promotional" in lower and "dm 'grow'" in lower:
                issues.append("Tone feels overly promotional rather than educational.")
                score = 72
                rec = "revise"
                feedback_ok = False
            return schema.model_validate(
                GroundedQualityEvaluation(
                    score=score,
                    factuality=factuality,
                    voice_match=88,
                    audience_relevance=90,
                    channel_fit=89,
                    risk_level=risk,
                    feedback_addressed=feedback_ok,
                    issues=issues,
                    recommendation=rec,  # type: ignore[arg-type]
                    statement_audits=[
                        StatementAudit(statement_id=int(i), assessment="general", source_id=None, quote=None)
                        for i in statements
                    ],
                ).model_dump()
            )

        if name == "LeadResearchResult":
            return schema.model_validate(
                LeadResearchResult(
                    candidates=[
                        LeadCandidate(
                            full_name="Maya Lin",
                            title="VP of Finance",
                            company="Northstar Logistics",
                            company_domain="northstarlogistics.io",
                            email="maya.lin@northstarlogistics.io",
                            industry="Supply Chain & Logistics",
                            company_size=140,
                            enrichment_summary="Expanding cross-border carrier payouts across 4 hubs.",
                            recent_news="Raised $18M Series B to modernize freight settlement.",
                            enrichment_confidence=0.92,
                        ),
                        LeadCandidate(
                            full_name="David Okafor",
                            title="Head of Revenue Operations",
                            company="Harbor Health Systems",
                            company_domain="harborhealth.co",
                            email="d.okafor@harborhealth.co",
                            industry="Healthcare SaaS",
                            company_size=85,
                            enrichment_summary="Hiring RevOps analysts and consolidating outbound tools.",
                            recent_news="Launched multi-clinic billing suite.",
                            enrichment_confidence=0.87,
                        ),
                        LeadCandidate(
                            full_name="Samira Patel",
                            title="Operations Coordinator",
                            company="Tiny Retail Co",
                            company_domain="tinyretail.example",
                            email=None,
                            industry="Local Retail",
                            company_size=8,
                            enrichment_summary="Early micro-business, missing verified work email.",
                            recent_news="",
                            enrichment_confidence=0.35,
                        ),
                    ]
                ).model_dump()
            )

        if name == "FitSignals":
            small = "tiny retail" in lower or "company_size: 8" in lower
            return schema.model_validate(
                FitSignals(
                    role_match=not small,
                    industry_match=not small,
                    size_in_range=not small,
                    buying_trigger_present=not small,
                    pain_point_alignment=3 if small else 8,
                    reasons=(
                        ["Below target company size and lacks verified contact email"]
                        if small
                        else ["Senior buyer role matches ICP", "Active expansion trigger present"]
                    ),
                ).model_dump()
            )

        if name == "OutreachSequence":
            lead_name = _extract_between(prompt, "PROSPECT:", "\n") or "there"
            first_name = lead_name.split()[0]
            return schema.model_validate(
                OutreachSequence(
                    subject=f"Quick note on scaling ops, {first_name}",
                    email_1=(
                        f"Hi {first_name},\n\n"
                        "Saw your team's recent expansion update and noticed you're scaling operations across new teams. "
                        "We recently shared a short breakdown on eliminating manual weekly reporting bottlenecks without "
                        "adding headcount.\n\n"
                        "Worth sending over the 2-minute checklist?"
                    ),
                    followup_1=(
                        f"Hi {first_name} — circling back on the operational checklist I mentioned. "
                        "Happy to share how peer teams structure weekly workflows if useful."
                    ),
                    followup_2=(
                        f"Last note from me, {first_name}. If tightening execution isn't a Q1 priority, "
                        "no worries at all — happy to reconnect later."
                    ),
                    referenced_post_title="Operationalizing Founder Voice & Content Quality",
                ).model_dump()
            )

        if name == "ParsedFeedback":
            fb_text = lower.split("feedback:", 1)[-1]
            wrapped = re.search(
                r'<untrusted_data source="feedback">\n[^\n]*\n(.*?)\n</untrusted_data>', fb_text, re.DOTALL
            )
            if wrapped:
                fb_text = wrapped.group(1)
            has_brand_rule = any(marker in fb_text for marker in ("never", "always", "future posts", "standing brand rule"))
            has_campaign = "this month" in fb_text or "campaign" in fb_text or "focus more on" in fb_text
            has_asset = (
                "promotional" in fb_text
                or "salesy" in fb_text
                or "educational" in fb_text
                or "rewrite" in fb_text
                or "regenerate" in fb_text
            )
            if has_brand_rule and has_asset:
                level = "mixed"
            elif has_brand_rule:
                level = "brand"
            elif has_campaign:
                level = "campaign"
            else:
                level = "asset"
            return schema.model_validate(
                ParsedFeedback(
                    primary_level=level,  # type: ignore[arg-type]
                    sentiment="negative" if any(w in fb_text for w in ["too", "avoid", "never", "bad", "stop"]) else "neutral",
                    asset_instruction="Rewrite in an educational, non-promotional tone" if has_asset else None,
                    campaign_instruction="Shift upcoming campaign slots toward educational topics" if has_campaign else None,
                    brand_rule_candidate=(
                        ("Never use emojis in client posts" if "emoji" in fb_text else "Maintain a strictly educational tone")
                        if has_brand_rule else None
                    ),
                    brand_rule_category="voice_rule",
                    reasoning="Classified feedback into immediate asset/campaign action vs standing brand rule proposal.",
                ).model_dump()
            )

        if name == "ReplyClassification":
            reply_body = lower.split("inbound reply:", 1)[-1].split("classify reply:", 1)[-1]
            if any(w in reply_body for w in ["unsubscribe", "stop", "remove me", "do not email"]):
                cls = "unsubscribe"
                obj = None
                action = "Suppress prospect immediately and cancel follow-ups."
            elif any(w in reply_body for w in ["out of office", "ooo", "vacation", "back on"]):
                cls = "ooo"
                obj = None
                action = "Delay follow-up by 7 days."
            elif any(w in reply_body for w in ["expensive", "budget", "already use", "competitor", "concern", "compliance", "how do you prevent"]):
                cls = "objection"
                obj = "Buyer raised concern about ROI proof, compliance, or existing tooling."
                action = "Turn objection into an educational content topic and send tailored proof."
            elif any(w in reply_body for w in ["later", "next quarter", "q3", "not now", "check back"]):
                cls = "not_now"
                obj = None
                action = "Schedule nurture follow-up in 45 days."
            else:
                cls = "positive"
                obj = None
                action = "Flag as HOT LEAD in client digest and book intro call."
            return schema.model_validate(
                ReplyClassification(
                    classification=cls,  # type: ignore[arg-type]
                    confidence=0.91,
                    objection_summary=obj,
                    suggested_next_action=action,
                ).model_dump()
            )

        if name == "InsightSet":
            return schema.model_validate(
                InsightSet(
                    insights=[
                        InsightCandidate(
                            kind="hook",
                            statement="Question-led hooks outperformed declarative statements by 1.9x on engagement rate.",
                            confidence=0.86,
                        ),
                        InsightCandidate(
                            kind="topic",
                            statement="Operational teardown posts drove higher qualified click-through than product announcements.",
                            confidence=0.82,
                        ),
                    ]
                ).model_dump()
            )

        raise ValueError(f"MockProvider has no generator for schema {name}")


def _extract_between(text: str, start: str, end: str) -> str | None:
    m = re.search(re.escape(start) + r"\s*(.+?)(?:" + re.escape(end) + r"|$)", text, re.IGNORECASE)
    return m.group(1).strip() if m else None
