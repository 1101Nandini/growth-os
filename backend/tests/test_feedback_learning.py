import uuid
from sqlalchemy import select
from app.core.database import SessionLocal
from app.models.brand import KnowledgeChunk
from tests.conftest import OP_HEADERS


async def test_emoji_feedback_changes_draft_and_duplicate_rewrite_keeps_version(api_client, make_test_client):
    client = await make_test_client("Emoji feedback", policy="full_review")
    started = await api_client.post(
        f"/api/v1/clients/{client['id']}/workflows/start", headers=OP_HEADERS,
        json={"workflow_name": "content", "brief": "A checklist for releasing founder posts"},
    )
    asset_id = started.json()["state_summary"]["asset_id"]
    path = f"/api/v1/assets/{asset_id}"
    revision = await api_client.post(f"{path}/regenerate", headers=OP_HEADERS, json={"feedback": "add more emojis."})
    assert revision.status_code == 200, revision.text
    assert revision.json()["version"] == 2
    versions = (await api_client.get(f"{path}/versions", headers=OP_HEADERS)).json()
    assert "🚀" in versions[0]["body"] and "🚀" not in versions[1]["body"]

    repeated = await api_client.post(f"{path}/regenerate", headers=OP_HEADERS, json={"feedback": "add more emojis."})
    assert repeated.status_code == 422, repeated.text
    current = (await api_client.get(f"{path}/versions", headers=OP_HEADERS)).json()
    assert [version["id"] for version in current] == [version["id"] for version in versions]
    approved = await api_client.post(f"{path}/approve", headers=OP_HEADERS, json={})
    assert approved.json()["status"] == "scheduled"


async def test_feedback_regeneration_brand_proposal_and_edit_learning(api_client, make_test_client):
    client = await make_test_client("Learn Co", policy="full_review")
    cid = client["id"]

    # 1. Generate initial post
    run_resp = await api_client.post(
        f"/api/v1/clients/{cid}/workflows/start",
        headers=OP_HEADERS,
        json={"workflow_name": "content", "brief": "Operational lessons for busy founders"},
    )
    assert run_resp.status_code == 200
    asset_id = run_resp.json()["state_summary"]["asset_id"]

    # Standing-rule language submitted for a draft stays scoped to that draft.
    regen_path = f"/api/v1/assets/{asset_id}/regenerate"
    blank = await api_client.post(regen_path, headers=OP_HEADERS, json={"feedback": "   "})
    assert blank.status_code == 422
    regen_resp = await api_client.post(
        regen_path,
        headers=OP_HEADERS,
        json={"feedback": "Too promotional. Make it more educational. Never use emojis in this campaign."},
    )
    assert regen_resp.status_code == 200
    regen_data = regen_resp.json()
    assert regen_data["brand_rule_proposal_id"] is None
    proposals = await api_client.get(f"/api/v1/clients/{cid}/brand-proposals", headers=OP_HEADERS)
    assert proposals.json() == []

    vers_resp = await api_client.get(f"/api/v1/assets/{asset_id}/versions", headers=OP_HEADERS)
    vers = vers_resp.json()
    assert len(vers) >= 2
    v2, v1 = vers[0], vers[1]
    assert v2["parent_version_id"] == v1["id"]
    assert v2["feedback_id"] == regen_data["feedback_id"]
    assert "🚀" not in v2["body"] and "✨" not in v2["body"]

    brand_request = await api_client.post(
        f"/api/v1/clients/{cid}/feedback", headers=OP_HEADERS,
        json={"raw_text": "Never use emojis in client posts."},
    )
    assert brand_request.status_code == 201, brand_request.text
    prop_id = brand_request.json()["state_summary"]["proposal_id"]
    assert prop_id

    # BrandProfile stays at v1 until the operator confirms the explicit proposal.
    bp_before = (await api_client.get(f"/api/v1/clients/{cid}/brand-profile", headers=OP_HEADERS)).json()
    assert len(bp_before) == 1

    # Confirm proposal -> creates BrandProfile v2
    confirm_resp = await api_client.post(
        f"/api/v1/clients/{cid}/brand-proposals/{prop_id}/confirm",
        headers=OP_HEADERS,
    )
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["version"] == 2

    # 3. Operator Edit & Approve records edit_distance and embeds exemplar in pgvector
    edit_resp = await api_client.post(
        f"/api/v1/assets/{asset_id}/edit-approve",
        headers=OP_HEADERS,
        json={
            "body": "Three operator-edited rules for reliable founder publishing:\n1. Ground every metric.\n2. Keep hooks crisp.",
            "notes": "Tightened phrasing",
        },
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["status"] == "scheduled"

    async with SessionLocal() as db:
        chunks = list(
            (
                await db.execute(
                    select(KnowledgeChunk).where(
                        KnowledgeChunk.client_id == uuid.UUID(cid),
                        KnowledgeChunk.kind == "operator_edit",
                    )
                )
            ).scalars().all()
        )
    assert len(chunks) == 1
