# Growth OS

Growth OS is a done-for-you growth platform for a 12-client agency. The agency enters a founder brief once. A weekly cycle writes a company article and a founder LinkedIn post, finds and scores prospects, and prepares outreach. Agency operators handle approval exceptions. Founders can check a private scorecard, finished work, and qualified replies on their own schedule.

Built for the BOT.ai AI Engineer assessment with Next.js, FastAPI, PostgreSQL + pgvector, Redis/Arq, and LangGraph.

[Architecture](./ARCHITECTURE.md) · [Project overview](./PROJECT_OVERVIEW.md)

## Run the assessment demo

Copy `.env.example` to `.env` in the project root. Fill in the required values before starting Docker Compose.

| Environment variable | Value to set |
| --- | --- |
| `GEMINI_API_KEY` | A Gemini API key from the reviewer's Google AI Studio project, with quota for generation and embeddings. |
| `OPERATOR_API_KEY` | A random value generated locally. Use it as the `X-Operator-Key` request header in Swagger or Postman. The Next.js console gets it from Compose. |
| `MAGIC_LINK_SECRET` | A separate random value generated locally. Keep it stable across restarts so signed digest links and portal preview sessions stay valid. |
| `GROQ_API_KEY` | Optional. Enables Groq as a fallback for temporary Gemini text generation failures. |

Run `python -c "import secrets; print(secrets.token_urlsafe(32))"` twice to generate the operator key and signing secret. The template selects live Gemini by default.

```sh
docker compose up --build --wait -d
```

- [Operator console](http://localhost:3000) opens the client directory. A fresh setup starts with an empty directory.
- [Portal preview](http://localhost:3000/login) opens the executive view for a client you have onboarded.
- [FastAPI Swagger](http://localhost:8000/docs) exposes the underlying workflow API.

Docker Compose starts PostgreSQL, Redis, the API, the worker, and the frontend. For an offline run, set `GROWTH_AI_PROVIDER=mock` and `GROWTH_EMBEDDING_PROVIDER=hash`. LinkedIn, blog delivery, email, lead sourcing, and analytics use simulated adapters in both modes. The application binds to loopback.

### Five-minute walkthrough

1. **Onboard a founder.** From **Clients**, use **Add client**. Enter a company, founder bio, audience, and offer. Choose **Review every draft** to show the approval path. The onboarding workflow saves a versioned brand profile, supporting source notes, and an active campaign.
2. **Watch the weekly cycle.** Onboarding queues content, a founder post, and lead search after creating the campaign. The workspace shows each track's progress. Click **Queue weekly cycle** again to demonstrate that it reuses this week's runs. Open **Workflow runs** for step timings, model calls, and gate reasons.
3. **Review and deliver.** In the approval queue, review an article, founder post, or prospect email as the agency. Approval resumes paused content from its checkpoint and queues a simulated delivery. The worker drains the outbox every two minutes. You can trigger `POST /api/v1/admin/cron/publish_tick` in Swagger to advance it during the walkthrough.
4. **Show a qualified reply.** In the workspace's **Leads** tab, simulate a reply such as “Let's book a 15-minute intro next week.” Open the scorecard to see the qualified lead. Open the signed digest or use **Portal preview** for that same company.

The live check verifies that the content agent reports Gemini as the provider, generates a changed draft on revision, and blocks an unsupported `340%` claim via deterministic validation. The offline check also verifies the brand-rule proposal and confirmation path.

```sh
python -m pip install httpx
python scripts/demo_e2e.py --provider gemini --all-api
```

Use the script on a disposable verification stack. Each run supplies a fresh brief and checks onboarding, weekly dispatch, draft generation and revision, approval, simulated delivery, replies, reporting, and the founder portal. The `--all-api` option checks the OpenAPI operations, including expected validation responses and the disabled slug-login routes. Pass `--provider mock` for the offline path, and `--base-url` or `--frontend-url` if you use different ports. Set `OPERATOR_API_KEY` in the shell running the script to the same value you set in `.env`.

The live walkthrough passed twice with Gemini 3.5 Flash-Lite and exercised all 54 versioned API operations. On local Docker, onboarding took 5.7–5.8 seconds, draft model calls took 2.0–2.3 seconds each, and the three queued tracks reached review or completion within 7.7–12.3 seconds of polling. The second run had a 5.9 ms median API read across 109 API requests. After adding Groq fallback, all 20 backend regression tests passed. The offline golden suite passed 11 cases.

## Architecture

```mermaid
flowchart LR
    Operator[Agency operator] --> Console[Next.js console]
    Founder[Founder] --> Portal[Next.js portal]
    Console --> API[FastAPI]
    Portal --> API
    API --> DB[(PostgreSQL + pgvector)]
    API --> Queue[(Redis queue)]
    Queue --> Worker[Arq worker and scheduler]
    Worker --> Graph[LangGraph workflows]
    Graph --> DB
    Graph --> AI["Gemini text with optional Groq fallback"]
    Graph --> Review{Policy gate}
    Review -->|Needs approval| Console
    Review -->|Approved| Outbox[PostgreSQL outbox]
    Outbox --> Adapters[Simulated delivery adapters]
```

| Area | How it works |
| --- | --- |
| **Onboarding** | A founder brief and optional site extract feed structured brand and campaign generation. Brand rules and supporting source snippets are tenant-scoped. |
| **Recurring campaigns** | At worker startup and at minute 10 each UTC hour, the scheduler checks for onboarded tenants with a current campaign. It queues one blog draft, one founder post, and one lead run per tenant and ISO week. It selects the most recently created eligible campaign and rotates through its planned topics. |
| **AI and policy** | Content combines deterministic checks, a structured model judge, and the tenant's review policy. Critical findings prevent automatic publishing. Email outreach goes through deterministic checks and honors full-review policy. The harness logs model usage and checks budgets before calls. |
| **Resumability** | Tenant-scoped database keys deduplicate concurrent dispatches. LangGraph saves execution state in PostgreSQL. A worker recovers stale queued or running work, and an agency approval resumes the saved draft. |
| **Delivery** | Approved versions enter an outbox. The worker claims rows with `FOR UPDATE SKIP LOCKED` and tracks success, retry, and uncertainty. A lead becomes contacted when its initial email delivery is confirmed. |
| **Reporting** | Scorecards use outcome metrics such as qualified leads. Impressions and clicks appear separately. A weekly insights job creates a signed digest that can be opened from the console. |

### Verify the backend

With the Compose stack running, create and activate a Python virtual environment, then run from `backend/`.

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
python -m app.evals run
```

For an existing local `.env`, use `127.0.0.1` in any database, checkpointer, and Redis URLs when running Python on the host. The Compose stack exposes those ports on IPv4 loopback.

From `frontend/`, run `npm ci` and `npm run build` to verify the production frontend build.

### Live AI and Groq fallback

Set `GROWTH_AI_PROVIDER=gemini` for live text generation. The default text models are Gemini 3.5 Flash-Lite and Gemini 2.5 Flash as its backup. With `GROQ_API_KEY` set, Growth OS can switch to Groq when the Gemini chain times out, is rate-limited, or returns a temporary server error. `GROQ_MODEL` defaults to `openai/gpt-oss-20b` in Docker Compose.

For the hosted demo, set `GROQ_API_KEY` in the Render web service’s **Environment** and redeploy. The local `.env` only configures local runs. On either deployment, check `text_fallback_provider` through the health endpoint (`/api/v1/health` locally, `/ready` on Render). Workflow traces report which provider and model answered.

Groq text output goes through the same schema validation and approval checks. Gemini continues to provide embeddings. If every configured text provider fails, use **Resume from Checkpoint** on the failed workflow after the provider recovers. Keep the embedding provider consistent with vectors already stored in the workspace.

An isolated Render service simulated HTTP `503` responses from both Gemini models and received a schema-valid campaign plan from live Groq in **705 ms**. The verification ran separately from the assessment service. [Render verification code](https://github.com/1101Nandini/growth-os/blob/91b4701878ed847425b3f5ac7c6c729f03c4ce61/deploy/render-fallback-check.py)

## Launch scope

This submission demonstrates the complete operations loop with simulated integrations. Local operator access and client portal previews are enabled by Compose for the assessment. A real 12-client launch needs agency and client identity with tenant memberships, credentialed publishing and CRM integrations, inbound provider webhooks, and production delivery and reconciliation guarantees. The current follow-up and reporting jobs can be exercised locally through the mock adapters.
