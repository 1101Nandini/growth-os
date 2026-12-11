import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError

from app.agents.graphs import feedback
from app.schemas.content import RegenerateRequest
from app.workflows import step_tracker


def test_regeneration_rejects_whitespace_feedback():
    with pytest.raises(ValidationError):
        RegenerateRequest(feedback=" \t\n ")


async def test_draft_feedback_cannot_create_brand_rule_or_replan_campaign(monkeypatch):
    client_id, feedback_id, campaign_id, run_id = (uuid.uuid4() for _ in range(4))
    stored = SimpleNamespace(
        client_id=client_id, target_type="asset", target_id=uuid.uuid4(),
        raw_text="Never use emojis. Change the rest of this campaign to focus on hiring.",
    )
    db = AsyncMock()
    db.add = Mock()
    db.get.return_value = stored

    @asynccontextmanager
    async def session():
        yield db

    monkeypatch.setattr(feedback, "SessionLocal", session)
    monkeypatch.setattr(step_tracker, "record_step_start", AsyncMock())
    monkeypatch.setattr(step_tracker, "record_step_end", AsyncMock())
    harness = AsyncMock()
    graph = feedback.build_feedback_graph(harness=harness)
    result = await graph.ainvoke({
        "client_id": str(client_id), "workflow_run_id": str(run_id),
        "feedback_id": str(feedback_id), "campaign_id": str(campaign_id),
        "asset_id": str(stored.target_id), "raw_text": stored.raw_text,
    })

    assert result["proposal_id"] is None
    assert result["actions_taken"] == []
    assert stored.level == "asset" and stored.status == "applied"
    assert stored.parsed["asset_instruction"] == stored.raw_text
    assert stored.parsed["brand_rule_candidate"] is None
    assert stored.parsed["campaign_instruction"] is None
    db.add.assert_not_called()
    harness.invoke_structured.assert_not_awaited()
