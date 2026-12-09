from typing import Any
from app.agents.graphs.content import build_content_graph
from app.agents.graphs.feedback import build_feedback_graph
from app.agents.graphs.insights import build_insights_graph
from app.agents.graphs.lead_generation import build_lead_generation_graph
from app.agents.graphs.onboarding import build_onboarding_graph
from app.ai.harness import AgentHarness
from app.workflows.checkpointer import get_checkpointer


def get_compiled_graph(workflow_name: str, *, harness: AgentHarness | None = None, checkpointer: Any = None):
    cp = checkpointer or get_checkpointer()
    if workflow_name in {"content", "personal_brand"}:
        return build_content_graph(checkpointer=cp, harness=harness)
    if workflow_name == "onboarding":
        return build_onboarding_graph(checkpointer=cp, harness=harness)
    if workflow_name == "lead_generation":
        return build_lead_generation_graph(checkpointer=cp, harness=harness)
    if workflow_name == "feedback":
        return build_feedback_graph(checkpointer=cp, harness=harness)
    if workflow_name == "insights":
        return build_insights_graph(checkpointer=cp, harness=harness)
    raise ValueError(f"Unknown workflow '{workflow_name}'")
