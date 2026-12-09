# Growth OS — Project Overview, What We Built & Our Thinking

This document explains **Growth OS** in plain language: what the client problem actually asked for, how we solved it, how the AI agents fit together behind the scenes, and the reasoning behind our key decisions.

*(If you want the deep engineering specs, schemas, and diagrams, see [ARCHITECTURE.md](./ARCHITECTURE.md). If you want to spin it up locally in 5 minutes, see [README.md](./README.md).)*

---

## 1. What Was the Requirement?

The core brief was straightforward on the surface, yet deceptively hard in practice:

> *"Our clients are busy founders and executives. They shouldn't have to touch anything — we run everything for them. We want one platform where Content Marketing, Founder Personal Branding, and Lead Generation all happen end to end. We have 12 clients waiting and want to onboard them next month."*

When you unpack that into what a real agency actually needs, five big requirements stand out:

1. **Truly "done-for-you" for the founder:** Founders don't want to log into a complicated AI prompt tool and babysit drafts. They want to share their story once during onboarding, let the agency + AI handle the weekly grind, and glance at a clean summary showing results (like qualified leads and finished posts) whenever they have two minutes.
2. **One connected system, not three disconnected tools:** Most agencies juggle separate tools for blog/LinkedIn writing, founder ghostwriting, and cold outreach. Here, everything needs to feed into everything else—for example, a founder's newly published post should be referenced in outbound prospect emails, and real objections heard from sales replies should shape next week's content topics.
3. **Works for *any* industry without rewriting code:** Those 12 waiting clients aren't all the same type of business. One might be a B2B scheduling SaaS (like Cal.com), another a consumer beauty brand (like Glossier), another a healthcare clinic, and another a logistics firm. The platform has to be **domain-agnostic**—the engine stays the same while each client's voice, audience, proof points, and rules live purely as data.
4. **Safe enough to publish under a real executive's name:** Blind AI automation is dangerous for founders. If an AI hallucinates a fake statistic ("we increased revenue by 340%") or sends an off-brand message, it damages a real person's reputation. The platform needs built-in safety checks and a clean way for agency operators to step in when something looks risky.
5. **Ready to run continuously for 12+ clients at once:** Strict separation between clients (Client A must *never* see or bleed into Client B's brand voice, leads, or portal), cost controls so one runaway loop doesn't burn through API budgets, and resilience if a server restarts or an AI model has an outage.

---

## 2. What We Built

We built **Growth OS** as a full working platform (web app + backend API + background worker + database with vector memory) organized around two distinct user experiences and a team of 7 specialist AI agents.

### A. Two Clear Experiences (Strict Role Separation)

- **The Agency Operator Console** (`/`): Where the agency team runs the show across all clients. From here, operators can onboard a new client in one screen, inspect or edit a client's Brand Profile, trigger or monitor weekly cycles, review flagged drafts in a central **Approval Queue**, simulate and classify lead replies, and watch workflow runs, step timings, and LLM spend.
- **The Client Executive Portal & Weekly Digest** (`/portal` & signed digest link): What the busy founder sees. It is white-labeled with their brand colors and logo, strictly locked to **only their company's data**, and stripped of operational clutter. Founders see a plain-English campaign verdict (*is this actually working?*), qualified leads ready for their calendar, and published pieces where they can leave one-tap feedback (approve, flag, or request a tweak).

### B. Onboarding Once → The "Brand Brain"

When an agency onboards a new client, they enter the company website, founder bio, target audience, offer, proof points, and banned phrases (plus optional call notes).

Growth OS safely reads the public website, combines it with the founder's notes, and builds a **versioned Brand Brain**:
- **Brand Kit:** Visual identity (logo, colors, tagline).
- **Brand Profile (v1, v2, v3…):** Voice rules, ideal customer profile (ICP), positioning, verified proof points, and hard "never say" banned words.
- **Knowledge Memory (Vector Store):** Chunks of verified source material, past winning posts, and approved edits stored in PostgreSQL (`pgvector`) so agents always retrieve real context before writing.

Because the Brand Brain is versioned, nothing gets silently overwritten—every time a client or operator teaches the system a new preference, it evolves cleanly.

### C. The 7 Specialist AI Agents (Like a Real Agency Team)

Instead of throwing everything at one giant "do-it-all" prompt—or letting 15 chatty agents argue in circles—we designed **7 focused specialist agents**, each with a clear job and strict structured outputs:

1. **Brand Intelligence Agent:** Reads onboarding inputs and public site content to extract voice rules, audience ICP, positioning, proof points, and a founder profile audit.
2. **Strategist Agent:** Turns the Brand Brain into a concrete **Campaign Plan**—objectives, content pillars, weekly calendar slots, and outcome goals. If a campaign underperforms or priorities shift, it can also run a scoped **Replan**.
3. **Content Creator Agent:** Writes company content (blogs, LinkedIn posts, newsletters) and founder personal-brand posts, always generating **two hook variants** grounded in the client's Brand Brain and past top-performing examples.
4. **Quality Evaluator Agent:** Acts as an internal editor and fact-checker, grading every draft on voice match, factual grounding against the client's real knowledge base, audience relevance, and reputational risk.
5. **Lead Intelligence Agent:** Uses an allowlisted set of research tools to find and enrich prospects matching the client's ICP, extracting structured fit signals (role match, industry, company size, buying trigger, pain alignment).
6. **Outreach Agent:** Writes personalized first-touch emails and follow-ups tied to each prospect's real trigger—and cross-references the client's recent published thought leadership so outreach feels cohesive, not spammy.
7. **Feedback & Insights Agent:** Handles the "learning loop":
   - Turns plain-English human feedback (like *"too formal, add emojis"* or *"stop mentioning pricing in cold emails"*) into targeted actions—either rewriting just this draft, adjusting the campaign, or proposing a permanent Brand Rule update.
   - Classifies inbound prospect replies (`positive`, `objection`, `not_now`, `unsubscribe`, `ooo`), automatically promoting hot leads, queuing follow-up drafts for objections, and feeding recurring objections back into future content ideas.
   - Translates real SQL-computed campaign numbers into plain-English weekly executive insights (without ever letting the AI invent metrics).

### D. Structured Workflows (LangGraph) Instead of Unpredictable Chat

The 7 agents do **not** randomly talk to each other. They run inside **5 structured, durable workflows** built with **LangGraph** (`onboarding`, `content / personal_brand`, `lead_generation`, `feedback`, and `insights`):

- Every step is checkpointed in PostgreSQL. If a worker crashes mid-run—or if a workflow intentionally **pauses** waiting for an agency operator to approve a draft—it resumes right from the exact step it stopped on without re-running or re-paying for earlier AI calls.
- A background scheduler (`Redis + Arq`) runs recurring weekly cycles automatically, drains approved deliveries via a reliable outbox queue, recovers stuck runs, and generates weekly executive digests.

### E. The 3-Layer Quality & Safety Gate

Every piece of content passes through three layers before it can go out:
1. **Layer 1 — Deterministic Code Checks (Zero AI guesswork):** Instantly catches hard violations like banned words, wrong length, missing structure, or unsupported numbers/percentages that don't appear in the client's verified proof points (for example, catching a made-up `"340%"` claim).
2. **Layer 2 — AI Editor Review:** The Quality Evaluator agent scores voice fit, factuality, and risk level.
3. **Layer 3 — Client Approval Policy:** Each client can be set to **Full Review** (every draft pauses for operator sign-off—great for newly onboarded founders), **Review by Exception** (high-scoring safe drafts auto-approve while risky or low-scoring ones pause for review), or **Auto**. Crucially, **critical safety failures can never auto-publish**, regardless of the client's setting.

### F. Closed-Loop Learning & Real-World Resilience

- **Feedback actually changes the system:** When an operator hits *Regenerate with Feedback* (or edits a draft), the platform creates a versioned v2 draft with a side-by-side diff, stores strong approved edits as future writing exemplars, and—if the feedback implies a lasting rule (like *"always include emojis"* or *"never use jargon"*)—creates a **Brand Rule Proposal** for one-click approval before modifying the Brand Profile.
- **Automatic AI model failover.** Growth OS uses Gemini for live text generation. When Gemini’s model chain has a temporary failure, the optional Groq provider can continue the same workflow with GPT-OSS 20B. The generated output goes through the same validation and approval rules, and the workflow history records which model answered. Gemini also provides embeddings.

---

## 3. Our Thoughts, Design Decisions & Trade-Offs

Building an AI platform for an agency isn't really about writing clever prompts—it's about **trust, predictability, and knowing where *not* to use AI**. Here are the core opinions that shaped Growth OS:

### 1. Don't use an LLM where normal code is better
LLMs are great at writing, summarizing, classifying tone, and synthesizing research. They are **terrible** at reliable math, strict policy enforcement, and consistent scoring.
- **Our choice:** Lead scores (0–100) are calculated by deterministic weighted code with a transparent breakdown (`role_match`, `industry_match`, `buying_trigger`, etc.)—the AI extracts the signals, code does the math. Similarly, banned-word checks, numeric claim checks, budget limits, rate limits, and campaign scorecard metrics are all enforced in plain code and SQL, never left to prompt instructions alone.

### 2. Workflows over "autonomous agent swarms"
Open-ended multi-agent chat looks exciting in demos, but in a real 12-client agency it's unpredictable, hard to debug, expensive, and impossible to cleanly pause for human sign-off.
- **Our choice:** Explicit LangGraph state machines with typed data passing between nodes. Every workflow run has a visible timeline showing which step ran, how long it took, which model answered, what it cost, and exactly why a draft was paused or approved.

### 3. Human-in-the-loop should *shrink* over time, not stay painful forever
If an agency has 12 clients (and eventually 100), operators cannot manually rewrite every post forever.
- **Our choice:** Start new clients on **Full Review**, capture operator edits and feedback as structured memory + Brand Rule Proposals, and once voice match is dialed in, switch the client to **Review by Exception**. Humans only touch the 10–20% of drafts that trigger a safety flag or low score.

### 4. Multi-tenancy has to be structural, not an afterthought
When you run competing or sensitive businesses on one platform, data leakage is fatal.
- **Our choice:** Every database query is scoped to a `client_id` through a shared repository layer, vector memory retrieval filters strictly by tenant, and the Client Portal uses its own separate proxy and signed session token—it never even has access to the agency operator key.

### 5. Be honest about what's live vs. what's simulated
The assessment runs the full workflow through FastAPI, the Redis worker, and PostgreSQL. With a Gemini key, it generates campaign plans, drafts, revisions, and reply classifications from the submitted brief. Groq provides a second text provider when configured. In a separate Render test, live Groq produced a valid campaign plan after both Gemini models returned simulated `503` errors. The README documents the live walkthrough and fallback setup.

At the same time, external delivery channels—actually posting to LinkedIn, sending live cold emails via SendGrid/Instantly, calling paid lead databases like Apollo/Clay, and pulling live social analytics—are currently behind cleanly separated **mock adapters** (clearly labeled as simulated). That was deliberate:
- It keeps the platform safe to demo without accidentally spamming real prospects or posting to real LinkedIn profiles.
- Because delivery already goes through a transactional **Outbox pattern** (with retries, idempotency, and reconciliation), swapping a mock adapter for a real API (like Apollo, Resend, or LinkedIn's API) is a localized integration step rather than an architectural rewrite.

### 6. What we would do next for a real 12-client launch (and scaling to 100+)
If we were turning this on for real paying clients next month, here is the exact shortlist we'd prioritize next:
1. **Identity & RBAC:** Replace the operator-gated portal preview with SSO and separate agency-member and client-user roles.
2. **Live Integrations & Webhooks:** Connect real email sending + domain warm-up, inbound reply webhooks, CRM sync (HubSpot/Salesforce), and live LinkedIn/CMS publishing with per-client OAuth tokens.
3. **Deduplicating Brand Rule Proposals:** Automatically merge repeated similar feedback (e.g., if an operator asks for emojis three times) into a single clean rule proposal rather than listing duplicates.
4. **Horizontal Scaling (12 → 100 clients):** Because the API and Arq workers are stateless and all execution state lives in PostgreSQL + Redis, scaling up mainly means adding more worker replicas, staggered weekly schedules per client (so 100 clients don't all fire at Monday 9:00 AM UTC), and per-tenant LLM spend quotas (already built into the harness).

---

## 4. Summary in One Paragraph

**Growth OS** turns a fragmented, manual three-service agency operation (**Content Marketing**, **Founder Personal Branding**, and **Lead Generation**) into one cohesive, domain-agnostic AI system. By combining a persistent **Brand Brain** per client, **7 specialist AI agents** coordinated inside durable **LangGraph workflows**, a **3-layer safety & quality gate**, and separate **Operator vs. Founder** interfaces, agencies can onboard new clients in minutes, run weekly growth loops automatically, keep humans in control of brand reputation, and continuously get smarter from every edit and prospect reply.
