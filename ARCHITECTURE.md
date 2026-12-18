# Growth OS — System Architecture & Engineering Review

This document explains the end-to-end architecture, agent orchestration, multi-tenancy model, guardrails, reliability patterns, and tradeoffs behind **Growth OS** — a done-for-you AI growth platform handling **Content Marketing**, **Founder Personal Branding**, and **Lead Generation** for busy founders and executives.

---

## 1. Product Goal & Design Philosophy

> *"Our clients are busy founders and executives. They shouldn't have to touch anything – we run everything for them. We want one platform where all of this happens end to end. We have 12 clients waiting and want to onboard them next month."*

That requirement drives **four non-negotiable engineering constraints**:

1. **Autonomy with Guardrails (not blind automation):** The platform runs weekly planning, drafting, outreach, follow-ups, and analytics automatically — *and knows when to stop and escalate to a human operator* before publishing anything risky under a founder's name.
2. **Domain-Agnostic Multi-Tenancy:** Nothing industry-specific lives in code. A B2B fintech SaaS founder, a dental implant clinic, a D2C skincare brand, and an executive coach all run on the exact same codebase — only their **Brand Brain** data changes.
3. **Role Separation:**
   - **Agency Operator Console (`/`, `/clients/[id]`, `/queue`, `/runs`):** Internal team manages all clients, handles Quality Gate exceptions, inspects workflow checkpoints, and tracks LLM spend.
   - **Tenant-Isolated Client Executive Portal (`/login` → `/portal`) & White-Label Digest (`/api/v1/digest/{token}`):** Busy founders see **only their own** branded view: campaign outcome verdicts, content feed with one-tap 👍/👎/↻ feedback, and hot leads ready for their calendar.
4. **Deterministic Reliability:** Free-form agent-to-agent chat is non-deterministic and hard to resume or audit. Growth OS uses **LangGraph StateGraphs** for durable execution and **7 specialist agents** that communicate strictly through shared typed state.

---

## 2. High-Level System Architecture

```mermaid
flowchart TD
    subgraph Client_Facing["Client-Facing Surfaces (Single-Tenant Isolated)"]
        PORTAL["Next.js Client Portal (/portal)<br/>HttpOnly Signed Bearer Cookie"]
        DIGEST["White-Label Weekly Digest<br/>Signed Magic Link HTML"]
    end

    subgraph Operator_Facing["Agency Operator Surfaces (Multi-Client Control Plane)"]
        DASH["Operator Console (/) · Workspace (/clients/[id])<br/>Approval Queue (/queue) · Runs & Costs (/runs)"]
    end

    PORTAL --> PPROXY["Next.js /api/portal-proxy<br/>(Bearer token only; NEVER operator key)"]
    DASH --> OPROXY["Next.js /api/proxy<br/>(Server-side X-Operator-Key)"]

    PPROXY --> API["FastAPI (/api/v1)"]
    OPROXY --> API
    DIGEST --> API

    API --> WS["WorkflowService<br/>Idempotency · Advisory Locks · Budget Pre-check"]
    WS --> REDIS["Redis + Arq Worker & Cron Scheduler"]
    REDIS --> LG

    subgraph LG["LangGraph Runtime (5 Graphs · 7 Consolidated Agents)"]
        G1["onboarding"]
        G2["content / personal_brand"]
        G3["lead_generation"]
        G4["feedback"]
        G5["insights"]
    end

    LG <--> CP["AsyncPostgresSaver Checkpoints<br/>thread_id = workflow_run_id"]
    LG --> HARNESS["Agent Harness<br/>RAG Context · ToolRegistry · Validation+Repair · Budgets · LLMCall Log"]
    HARNESS --> AI["Gemini 3.5 Flash-Lite and Gemini 2.5 Flash"]
    AI -->|Temporary failure| GROQ["Groq GPT-OSS 20B when configured"]
    HARNESS --> EMB["Gemini embeddings"]
    HARNESS --> TOOLS["Allowlisted Tools (SSRF WebFetcher, Mock Enrichment)"]

    LG --> PG["PostgreSQL 16 + pgvector<br/>Business Truth & Brand Brain Memory"]
    LG --> QG["3-Layer Quality Gate<br/>Deterministic Rules -> LLM Judge -> Policy Engine"]
    QG -->|Approved| OB["Transactional Outbox Table<br/>FOR UPDATE SKIP LOCKED + Reconciliation"]
    OB --> AD["Mock Adapters (LinkedIn · Email · Metrics)"]
```

---

## 3. Technology Stack & Rationale

| Layer | Technology | Why Chosen |
|---|---|---|
| **API** | FastAPI + Pydantic v2 | Async I/O, strict typed DTOs, automatic OpenAPI docs at `/docs`. |
| **Agent Orchestration** | LangGraph (`StateGraph`, `interrupt()`, `Command(resume=...)`) | Native checkpointing, conditional routing, human-in-the-loop pause/resume, and typed state reducers. |
| **Execution Persistence** | `langgraph-checkpoint-postgres` (`AsyncPostgresSaver` via `psycopg3` + `psycopg_pool`) | Persists graph state at super-step boundaries so worker crashes or operator reviews resume without repeating completed LLM calls. |
| **Business Persistence** | PostgreSQL 16 + `pgvector` + SQLAlchemy 2.0 (async `asyncpg`) + Alembic | Single durable store for relational business truth + 768-dim vector memory (`knowledge_chunks`). |
| **Background Jobs & Cron** | Redis + Arq (with `RUN_WORKER_IN_API` single-service option for Railway) | Lightweight async job queue + scheduled ticks (`publish_tick`, `reconcile_outbox`, `recover_stale_runs`, `followup_tick`, `metrics_ingest`, `weekly_insights`). |
| **LLM & Embeddings** | Google Gen AI SDK, Groq over HTTPS, and pluggable embeddings | Gemini handles primary text generation and 768-dimensional embeddings. Groq provides optional text failover. Auto mode selects offline text and hash embeddings when no Gemini key is configured. |
| **Frontend** | Next.js 15 App Router + TypeScript + Tailwind CSS | Minimal, clean operator & client views with server-side API proxies so secrets never enter the browser bundle. |
| **Deployment** | Docker Compose, Render Blueprint, and Railway service files | The assessment runs locally in Compose or on Render with a web service, PostgreSQL, and a Redis-compatible queue. |

---

## 4. Two-Layer Persistence & Crash Recovery

A common pitfall in LangGraph apps is **split-brain** between graph checkpoints and business tables. Growth OS solves this explicitly:

1. **1:1 Thread Mapping:** `workflow_runs.id == workflow_runs.thread_id`.
2. **Division of Responsibility:**
   - `AsyncPostgresSaver` (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`) owns **execution position, state channels, and pending `interrupt()` payloads**.
   - `workflow_runs` and `workflow_steps` (mirrored via the `@traced_node` decorator in `app/workflows/step_tracker.py`) own **tenant-scoped queryability, idempotency keys, heartbeats, errors, and observability timelines**.
3. **Concurrency Safety:** `WorkflowService.execute_run` acquires a Postgres session advisory lock (`pg_try_advisory_lock(hashtext(run_id))`) and validates `status == 'waiting_approval'` with `SELECT ... FOR UPDATE` before resuming an interrupt. Double-clicking Approve or concurrent worker recovery cannot double-execute a run or create duplicate outbox events.
4. **Crash Recovery:** Active runs update `heartbeat_at` every 5 seconds. On worker startup and every 2 minutes, `recover_stale_runs()` finds `running` runs with stale heartbeats and invokes `graph.ainvoke(None, config)` with the same `thread_id`, resuming from the last committed checkpoint without repeating already-completed nodes. Side-effecting nodes upsert business records by deterministic keys (`(workflow_run_id, slot_key)` and `idempotency_key`).

---

## 5. The 7 Consolidated Agents & Shared State

Rather than sprawling 15+ chatty agents, responsibilities are consolidated into **7 specialist agents** in `backend/app/agents/`, each backed by versioned prompt files (`backend/app/ai/prompts/*.v1.md`) and strict Pydantic output schemas:

| Agent | Module | Responsibilities | Output Schemas |
|---|---|---|---|
| **Brand Intelligence** | `brand_intelligence.py` | Extracts voice rules, ICP, positioning, offer, proof points, and banned words from public website text (SSRF-guarded) + pasted founder notes; audits founder profile. | `BrandProfileDraft`, `ProfileAudit` |
| **Strategist** | `strategist.py` | Owns campaign strategy: creates `CampaignPlan` (objectives, pillars, channels, outcome KPIs, content calendar slots) and executes scoped **Strategist Replan** for a single campaign. | `CampaignPlan` |
| **Content Creator** | `content_creator.py` | Generates company content (`linkedin_post`, `blog`, `newsletter`) and founder personal-brand posts (reusing the same graph with `service="personal_brand"`), always producing 2 hook variants grounded in Brand Brain + pgvector exemplars. | `DraftOutput` |
| **Quality Evaluator** | `quality_evaluator.py` | Layer 2 LLM judge scoring voice match, factual grounding against retrieved KB chunks, audience relevance, channel fit, risk level, and whether regeneration feedback was addressed. | `QualityEvaluation` |
| **Lead Intelligence** | `lead_intelligence.py` | Executes an allowlisted tool-use loop (`search_companies`, `search_people`, `get_company_news`, `enrich_person`) and extracts structured ICP fit signals from enriched prospects. | `LeadCandidate`, `FitSignals` |
| **Outreach** | `outreach.py` | Crafts personalized first-touch emails + 2 follow-ups referencing verified prospect triggers **and the client's recent published thought leadership** (cross-feed). | `OutreachSequence` |
| **Feedback & Insights** | `feedback_insights.py` | Parses free-text human feedback into scoped asset/campaign/brand instructions, classifies inbound lead replies (`positive | objection | not_now | unsubscribe | ooo`), and interprets SQL-computed campaign stats into insights (never invents numbers). | `ParsedFeedback`, `ReplyClassification`, `InsightSet` |

Agents **never call each other directly**. Nodes read from and return partial updates to typed `TypedDict` state channels (`GrowthWorkflowState`, `OnboardingWorkflowState`, `LeadWorkflowState`, `FeedbackWorkflowState`) using `operator.add` reducers where lists accumulate.

---

## 6. How Each Core Service Works End to End

Onboarding extracts brand rules, then indexes source chunks and plans the starter campaign in parallel. The starter campaign includes the `qualified_leads` KPI, which positive replies increment. After onboarding finishes, the scheduler queues the three weekly tracks and the operator workspace shows their progress.

### A. Content Marketing & Personal Branding (`agents/graphs/content.py`)
```mermaid
flowchart LR
    A[load_context<br/>BrandProfile + pgvector RAG + Insights] --> B[plan_or_use_slot<br/>Strategist]
    B --> C[generate_draft<br/>Content Creator · 2 Hooks]
    C --> D[evaluate_quality<br/>Layer 1 Rules + Layer 2 Judge + Layer 3 Policy]
    D -->|"critical fail or low score (regen < 2)"| C
    D -->|auto_approve| F[enqueue_publish_outbox]
    D -->|human_review| E["human_review<br/>LangGraph interrupt()"]
    E -->|approve / edit_approve| F
    E -->|"regenerate + feedback"| C
    E -->|reject| G[mark_rejected -> END]
    F --> H[END]
```
- **Personal Branding** reuses the exact same durable graph with `service="personal_brand"`, switching `ContentCreatorAgent` into candid first-person founder voice grounded in the founder's `BrandKit` bio and voice notes.
- **Strategist Replan (`POST /clients/{id}/campaigns/{campaign_id}/replan`)** invokes `StrategistAgent.replan()` with the new directive and updates `campaign.plan` (pillars + upcoming `content_slots`) strictly for that campaign without altering global `BrandProfile` rules.

### B. Lead Generation (`agents/graphs/lead_generation.py` + `services/replies.py`)
1. **`load_icp`:** Loads the client's active `BrandProfile` ICP + the client's **3 most recent published content/personal-brand posts** (cross-feed #1).
2. **`research_and_enrich` (Tool-Use Loop):** `LeadIntelligenceAgent` calls allowlisted tools through `ToolRegistry`:
   - `search_companies(industry)` → discovers target accounts.
   - `search_people(domain)` → finds decision makers.
   - `get_company_news(domain)` → fetches buying triggers.
   - `enrich_person(domain, full_name)` → returns email, summary, and `enrichment_confidence`.
3. **`score_leads` (Deterministic Explainable Scoring):**
   - `LeadIntelligenceAgent.extract_fit_signals()` converts prospect data into structured boolean/numeric signals (`role_match`, `industry_match`, `size_in_range`, `buying_trigger_present`, `pain_point_alignment`).
   - `services/lead_scoring.py` applies a **pure deterministic weighted formula (0–100)** producing an auditable `score_breakdown` (`role_match: 25`, `industry_match: 20`, `company_size_fit: 15`, `buying_trigger: 15`, `pain_alignment: 15`, `email_verified: 10`).
   - **Data Quality Guard:** Prospects missing a verified email, with `enrichment_confidence < 0.5`, or `score < 40` are automatically marked `disqualified` and never emailed.
4. **`generate_and_gate_outreach`:** For qualified leads, `OutreachAgent` generates a personalized first-touch email and two follow-ups. The workflow checks the draft and applies tenant review policy before enqueueing delivery. The worker marks the lead contacted and schedules follow-up after confirming first-touch delivery.
5. **Follow-ups & Reply Classification (`workers/scheduler.py`, `services/replies.py`):**
   - `followup_tick` sends scheduled follow-ups only to `contacted` leads (`followup_step < 2`), automatically skipping anyone who replied or unsubscribed.
   - When an inbound reply arrives (`POST /clients/{id}/leads/{lead_id}/replies`), `FeedbackInsightsAgent.classify_reply()` classifies it:
     - `positive` → promotes lead to `hot` (immediately surfaces in the Client Portal & Weekly Digest) and logs an outcome `Metric(name="qualified_leads")`.
     - `unsubscribe` → marks `unsubscribed` and clears `next_followup_at` (compliance suppression).
     - `objection` → creates an active `Insight(kind="objection")` read by the `Strategist` on future content plans (cross-feed #2).

---

## 7. Agent Harness, 3-Layer Quality Gate, & Guardrails

### Agent Harness (`app/ai/harness.py`)
Every LLM call passes through `AgentHarness.invoke_structured`:
- **Pre-call Budget Guard** checks both the client's `monthly_budget_usd` and the platform-wide `GLOBAL_DAILY_BUDGET_USD`. Exhaustion raises `BudgetExceededError` before generation and pauses the run as `paused_budget`.
- **Schema Validation and Repair** validates raw JSON locally with Pydantic v2. On `ValidationError`, the harness can request one repair within the remaining time budget.
- **Independent-Session Cost Logging:** Commits every `LLMCall` (`client_id`, `run_id`, `agent_name`, `prompt_version`, `provider`, `model`, `input_tokens`, `output_tokens`, `cost_usd`, `latency_ms`, `status`) in a separate DB session so rolled-back business transactions never erase cost records.
- **Prompt Injection & SSRF Defense:** `WebFetcher` (`integrations/web.py`) blocks private/loopback/link-local IPs, enforces HTTP/HTTPS, caps payload size (120KB), and explicitly refuses LinkedIn scraping. All external data (websites, prospect enrichment, replies, feedback) is wrapped in `<untrusted_data source="...">` tags.
- **PII Redaction:** Strips raw emails and phone numbers in logs and summaries.

### Text provider failover

The live path starts with the Gemini model chain. It defaults to `gemini-3.5-flash-lite` with `gemini-2.5-flash` as the same-provider backup. When `GROQ_API_KEY` is configured, the chain has up to 12 seconds of the default 25-second request budget. After a Gemini timeout, transport failure, rate limit, or eligible transient HTTP error, the Groq adapter uses the remaining time to request structured JSON from `openai/gpt-oss-20b` by default. Gemini authentication and request errors surface directly.

The workflow uses the same schema and quality gate regardless of which provider responds. The harness persists the actual provider, model, token counts, and elapsed time. Embeddings use their own provider configuration and stay in the workspace’s existing vector space.

In the isolated Render test, both Gemini SDK calls received simulated `503` errors. The production fallback implementation called Groq, validated its campaign plan, and returned in 705 ms. [Render verification code](https://github.com/1101Nandini/growth-os/blob/91b4701878ed847425b3f5ac7c6c729f03c4ce61/deploy/render-fallback-check.py)

### 3-Layer Quality Gate (`services/quality_gate.py` & `services/policy.py`)
1. **Layer 1 (Deterministic Python — zero LLM, provider-independent):**
   - Banned words & banned claim phrases (`critical`)
   - Matches complete metric values and units against brand proof points, source notes and retrieved knowledge. `2019`, `120%`, and `20 clients` cannot support `20%`. The rule still permits bare years and list numbers.
   - PII leakage (phone numbers, SSNs, raw emails in public posts) (`critical`)
   - Prompt-injection delimiter leakage (`critical`)
   - Channel length bounds and unapproved external URLs (`major`)
2. **Layer 2 (LLM Judge):** In the same call as the quality scoring, the judge classifies every numbered statement in the body, hooks, title and CTA. Concrete events, outcomes and other factual claims require a source ID and a verbatim supporting quote. Python checks coverage and verifies that quotes occur in the cited source. An unsupported claim, invalid citation, incomplete audit or deterministic metric failure sets factuality to `0` and risk to `critical`. The judge assesses whether a quote supports the statement. Generated drafts and approved copy can guide style. Source evidence comes from the operator brief, supplied proof points, and retrieved knowledge or founder notes.
3. **Layer 3 (Autonomy Policy Engine):** Routes per client policy (`autopilot`, `review_by_exception`, `full_review`).
   - **Safety Invariant:** A `critical` failure in Layer 1 or Layer 2 can **never** be overridden by a high score (e.g., 95/100) even on `autopilot`. It forces automatic regeneration (up to 2 tries) and then escalates to `human_review`. Approving a critically flagged item in `/queue` requires an explicit audited `override_reason`.

---

## 8. Outbox Publishing & Reconciliation (`services/publishing.py`)

External social/email APIs cannot participate in a PostgreSQL ACID transaction. Growth OS uses the **Transactional Outbox Pattern**:
1. When an asset is approved (auto or operator), `asset.status = "scheduled"` and `OutboxEvent(idempotency_key=f"asset:{asset.id}:v:{version.id}")` are written in the **same Postgres transaction**.
2. `process_pending_outbox` claims due rows with `SELECT ... FOR UPDATE SKIP LOCKED`, enforces per-`(client_id, channel)` rate limiting, and dispatches to the adapter (`MOCK` labelled).
3. If an adapter times out ambiguously, the event transitions to `uncertain` instead of blindly retrying.
4. `reconcile_uncertain_outbox` calls `adapter.lookup(idempotency_key)`: if the provider already published the post, it marks `sent` with the returned `external_id` (preventing duplicates); otherwise it resets to `pending` for safe retry.

---

## 9. Multi-Tenancy & Security Model

- **Data Isolation:** Every tenant-owned table includes `client_id` (indexed FK). `TenantRepository` (`repositories/base.py`) injects `.where(Model.client_id == self.client_id)` on every read/write and returns `404` (never `403`) on ownership mismatch so existence is never leaked.
- **Role-Separated Sessions:**
  - **Agency Operator Routes:** Protected by `require_operator` (`X-Operator-Key` with `hmac.compare_digest`), injected server-side by Next.js `/api/proxy/[...path]`.
  - **Client Executive Portal (`/api/v1/portal/*`):** Protected by `require_client_session` (signed Bearer token stored in `HttpOnly` cookie `gos_client_token`). `client_id` is derived **exclusively** from the verified token. Next.js `/api/portal-proxy/[...path]` forwards only the Bearer token and never attaches `X-Operator-Key`.
  - **Public Magic-Link Digest (`/api/v1/digest/{token}`):** Signed timed token verified against `digests.magic_token_hash` in Postgres, scoped strictly to that client's assets.
- **Production Security Roadmap:** Replace the development operator key and operator-gated portal preview with OIDC/JWT user-to-client memberships, and add PostgreSQL row-level security beneath `TenantRepository`.

---

## 10. Scoped Feedback, Learning Loop, & Scorecards

| Feedback Level | Example | System Action |
|---|---|---|
| **Asset** | *"Too promotional"* | Regenerates `AssetVersion` vN+1 linked to `parent_version_id` & `feedback_id`; re-runs Quality Gate verifying `feedback_addressed`. |
| **Campaign** | *"Focus on hiring this month"* | Strategist replans only that campaign's upcoming calendar slots; global brand identity stays untouched. |
| **Brand (Standing)** | *"Never use emojis"* | Creates a pending `BrandRuleProposal`. Only after operator confirmation does it mint `BrandProfile` vN+1 (full audit history, never silent mutation). |

- **Scope comes from the submission.** The Approvals feedback field opens empty and saves feedback for the current draft. Portal and digest regeneration use the same asset scope. A standing rule goes through general brand feedback and requires operator confirmation. Campaign feedback targets a campaign explicitly.
- **Voice-Drift Metric:** Every operator Edit & Approve computes normalized `SequenceMatcher` `edit_distance` (stored on `Review`) and embeds the edited copy into `knowledge_chunks(kind="operator_edit")` for future RAG few-shot retrieval. Falling weekly edit distance measures learning.
- **Campaign Scorecards (`services/scorecard.py`):** Computed strictly in SQL/Python (never LLM math) by pro-rating outcome KPI targets against elapsed campaign time (`too_early | exceeding | on_track | underperforming`), separating outcome KPIs (`qualified_leads`, `meetings_booked`) from vanity metrics (`impressions`, `clicks`).

---

## 11. Scaling 12 → 100 Clients & Verification

- **Scaling Path:** Horizontal stateless API + Arq workers, per-tenant fair queues, Postgres RLS, Gemini context caching / batch API for non-urgent weekly insights. At 4 posts/client/week across 100 clients (400 posts/week), `review_by_exception` at ~80% auto-approval reduces human review load to ~80 exceptions/week (~2 operators).
- **Automated Verification:**
  - `pytest -v` runs the suite against local Postgres and `AsyncPostgresSaver`. Coverage includes tenant isolation, workflow recovery, the publishing gate, feedback scope and `BrandRuleProposal` versioning, outbox reconciliation, budget exhaustion, and scorecards.
  - `python -m pytest --noconftest -v tests/test_quality_gate.py tests/test_feedback_scope.py` runs the guardrail regressions from `backend/` without Postgres or provider keys. The cases cover the `20%` versus `2019` bypass, invented events, missing and fabricated citations, overconfident scores, and draft feedback phrased as a standing rule.
  - From `backend/`, run `python -m app.evals run --live` to exercise the application agents with Gemini on synthetic examples. `quality_gate` runs deterministic checks such as the `20%` versus `2019` regression. `factuality` covers an invented event, a real number attached to the wrong metric, and a supported claim. `feedback_parser` checks one-off requests and explicit future rules, and `reply_classifier` checks expected reply labels. The offline command replays fixed factuality responses and uses mocks for the other model suites. The JSON report at `app/evals/results/latest.json` includes expected and actual results, and the CLI exits with status 1 if a case fails.
  - `python scripts/demo_e2e.py --provider gemini --all-api`: end-to-end verification with live Gemini and simulated delivery, plus coverage of the versioned API operations.
