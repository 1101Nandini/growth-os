import asyncio
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

from google.genai.errors import ServerError

from app.ai.gemini import GeminiProvider, GeminiWithFallback
from app.ai.groq import GroqProvider
from app.schemas.campaign import CampaignPlan


async def check_fallback():
    attempted = []
    gemini = GeminiProvider(api_key="synthetic-verification-key")

    async def fail_with_503(*, model, **kwargs):
        attempted.append({"model": model, "status": 503})
        raise ServerError(503, {
            "error": {"code": 503, "status": "UNAVAILABLE", "message": "Controlled test outage"}
        })

    # Inject the error at the SDK boundary. Both Gemini model attempts and the
    # transition to Groq still run through the production provider code.
    gemini.client = SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(generate_content=fail_with_503))
    )
    groq = GroqProvider(os.environ["GROQ_API_KEY"], "openai/gpt-oss-20b")
    try:
        result = await GeminiWithFallback(gemini, groq).generate_structured(
            prompt="Create a 30-day campaign for a fictional tool that helps logistics finance teams reconcile invoices. Include two content topics and a qualified_leads KPI.",
            schema=CampaignPlan,
            model="gemini-3.5-flash-lite",
            timeout_s=25,
        )
        assert [call["model"] for call in attempted] == ["gemini-3.5-flash-lite", "gemini-2.5-flash"]
        assert result.provider == "groq" and result.output_tokens > 0
        assert isinstance(result.parsed, CampaignPlan)
        return {
            "status": "passed",
            "source_commit": "8a40ccfa07a6615be5a27a7596d2a4e44f2e5735",
            "render_commit": os.getenv("RENDER_GIT_COMMIT"),
            "gemini_simulated": attempted,
            "live_provider": result.provider,
            "live_model": result.model,
            "output_tokens": result.output_tokens,
            "latency_ms": result.latency_ms,
        }
    finally:
        await groq.client.aclose()


try:
    report = asyncio.run(check_fallback())
except Exception as exc:
    report = {"status": "failed", "error_type": type(exc).__name__}
    response = getattr(exc, "response", None)
    if response is not None:
        report["http_status"] = response.status_code
result_json = json.dumps(report).encode()
print(result_json.decode(), flush=True)


class ResultOnly(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/result"):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(result_json)))
        self.end_headers()
        self.wfile.write(result_json)


HTTPServer(("0.0.0.0", int(os.getenv("PORT", "10000"))), ResultOnly).serve_forever()
