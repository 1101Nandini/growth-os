import uuid
from difflib import SequenceMatcher
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.agents.content_creator import ContentCreatorAgent, revision_matches
from app.agents.quality_evaluator import QualityEvaluatorAgent
from app.ai.harness import AgentHarness
from app.config import settings
from app.models.asset import Asset, AssetVersion, Review
from app.models.brand import BrandProfile
from app.models.client import Client
from app.models.feedback import Feedback
from app.models.workflow import WorkflowRun
from app.repositories.base import TenantRepository
from app.services.memory import store_knowledge_chunks
from app.services.policy import decide_policy
from app.services.publishing import enqueue_outbox
from app.services.quality_gate import run_deterministic_checks
from app.workflows.service import WorkflowService


def compute_edit_distance(original: str, edited: str) -> float:
    if original == edited:
        return 0.0
    ratio = SequenceMatcher(None, original, edited).ratio()
    return round(max(0.0, min(1.0, 1.0 - ratio)), 4)


async def _load_asset_and_version(db: AsyncSession, client_id: uuid.UUID, asset_id: uuid.UUID) -> tuple[Asset, AssetVersion]:
    repo = TenantRepository(db, client_id)
    asset = await repo.assert_owned(Asset, asset_id, detail="Asset not found")
    if asset.current_version_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Asset has no version")
    ver = await repo.assert_owned(AssetVersion, asset.current_version_id, detail="Asset version not found")
    return asset, ver


async def approve_asset(
    *,
    db: AsyncSession,
    client_id: uuid.UUID,
    asset_id: uuid.UUID,
    selected_hook_index: int = 0,
    notes: str | None = None,
    override_reason: str | None = None,
    wf_service: WorkflowService | None = None,
) -> Asset:
    asset, ver = await _load_asset_and_version(db, client_id, asset_id)
    if ver.hook_variants and selected_hook_index < len(ver.hook_variants):
        ver.selected_hook = ver.hook_variants[selected_hook_index]

    # Critical safety guard: require explicit override_reason to approve an asset with critical gate failures
    has_crit = bool((ver.deterministic_checks or {}).get("has_critical")) or (
        (ver.quality_scores or {}).get("risk_level") == "critical"
    )
    if has_crit and not (override_reason and override_reason.strip()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Asset has critical safety/factuality failures. Provide override_reason or regenerate.",
        )

    db.add(
        Review(
            client_id=client_id,
            asset_id=asset.id,
            asset_version_id=ver.id,
            decision="approved",
            operator="operator",
            edit_distance=0.0,
            notes=notes,
            override_reason=override_reason,
        )
    )
    await store_knowledge_chunks(
        db=db,
        client_id=client_id,
        kind="approved_asset",
        source=f"asset:{asset.id}:v{ver.version}",
        source_id=ver.id,
        texts=[f"{ver.selected_hook or ''}\n\n{ver.body}"],
    )
    await db.commit()

    svc = wf_service or WorkflowService()
    run = await db.get(WorkflowRun, asset.workflow_run_id) if asset.workflow_run_id else None
    if run is not None and run.status == "waiting_approval":
        await svc.resume_run(
            run_id=run.id,
            client_id=client_id,
            decision={"action": "approve", "version_id": str(ver.id)},
        )
    else:
        await enqueue_outbox(
            db=db,
            client_id=client_id,
            asset=asset,
            version=ver,
            channel=asset.channel,
            payload={
                "title": asset.title,
                "hook": ver.selected_hook or "",
                "body": ver.body,
                "cta": ver.call_to_action,
                "hashtags": ver.hashtags,
            },
        )
        await db.commit()

    await db.refresh(asset)
    return asset


async def edit_and_approve_asset(
    *,
    db: AsyncSession,
    client_id: uuid.UUID,
    asset_id: uuid.UUID,
    edited_body: str,
    selected_hook: str | None = None,
    call_to_action: str | None = None,
    notes: str | None = None,
    override_reason: str | None = None,
    wf_service: WorkflowService | None = None,
) -> Asset:
    asset, prev_ver = await _load_asset_and_version(db, client_id, asset_id)
    run = await db.get(WorkflowRun, asset.workflow_run_id) if asset.workflow_run_id else None
    source_brief = (run.input_payload or {}).get("source_brief") if run else None
    hook = selected_hook or prev_ver.selected_hook
    cta = call_to_action if call_to_action is not None else prev_ver.call_to_action

    quality = prev_ver.quality_scores or {}
    if asset.service in {"content", "personal_brand"}:
        harness = AgentHarness()
        ctx = await harness.build_context(db, client_id, asset.title)
        det, evaluated = await QualityEvaluatorAgent(harness).evaluate(
            db=db,
            client_id=client_id,
            run_id=run.id if run else None,
            draft={
                "title": asset.title,
                "body": edited_body,
                "hook_variants": [hook] if hook else [],
                "call_to_action": cta,
                "hashtags": prev_ver.hashtags,
            },
            channel=asset.channel,
            brand_profile=ctx["brand_profile"],
            kb_chunks=ctx["retrieved_knowledge"],
            source_brief=source_brief,
        )
        quality = evaluated.model_dump()
    else:
        profile = (
            await db.execute(
                select(BrandProfile)
                .where(BrandProfile.client_id == client_id, BrandProfile.is_active.is_(True))
                .order_by(BrandProfile.version.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        det = run_deterministic_checks(
            body=edited_body,
            hooks=[hook] if hook else [],
            channel=asset.channel,
            brand_profile={
                "banned_words": profile.banned_words,
                "banned_claims": profile.banned_claims,
                "proof_points": profile.proof_points,
            } if profile else {},
            extra_texts=[cta] if cta else [],
        )
    has_critical = det.has_critical or quality.get("risk_level") == "critical"
    issues = [i.message for i in det.issues] + quality.get("issues", [])
    if has_critical and not (override_reason and override_reason.strip()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Edited draft failed critical safety check: {issues}",
        )

    max_v = int(
        (await db.execute(select(func.coalesce(func.max(AssetVersion.version), 0)).where(AssetVersion.asset_id == asset.id))).scalar_one()
        or 0
    )
    new_ver = AssetVersion(
        client_id=client_id,
        asset_id=asset.id,
        version=max_v + 1,
        hook_variants=[hook] if hook else [],
        selected_hook=hook,
        body=edited_body,
        call_to_action=cta,
        hashtags=prev_ver.hashtags,
        parent_version_id=prev_ver.id,
        created_by="operator",
        prompt_version=prev_ver.prompt_version,
        deterministic_checks=det.model_dump(),
        quality_scores=quality,
        gate_decision="human_review" if has_critical else "auto_approve",
        gate_reasons=issues,
    )
    db.add(new_ver)
    await db.flush()
    asset.current_version_id = new_ver.id

    edit_dist = compute_edit_distance(prev_ver.body, edited_body)
    db.add(
        Review(
            client_id=client_id,
            asset_id=asset.id,
            asset_version_id=new_ver.id,
            decision="edited_approved",
            operator="operator",
            edit_distance=edit_dist,
            notes=notes,
            override_reason=override_reason,
        )
    )
    await store_knowledge_chunks(
        db=db,
        client_id=client_id,
        kind="operator_edit",
        source=f"asset:{asset.id}:v{new_ver.version}",
        source_id=new_ver.id,
        texts=[f"{new_ver.selected_hook or ''}\n\n{new_ver.body}"],
        metadata={"edit_distance": edit_dist},
    )
    await db.commit()

    svc = wf_service or WorkflowService()
    if run is not None and run.status == "waiting_approval":
        await svc.resume_run(
            run_id=run.id,
            client_id=client_id,
            decision={"action": "edit_approve", "version_id": str(new_ver.id)},
        )
    else:
        await enqueue_outbox(
            db=db,
            client_id=client_id,
            asset=asset,
            version=new_ver,
            channel=asset.channel,
            payload={
                "title": asset.title,
                "hook": new_ver.selected_hook or "",
                "body": new_ver.body,
                "cta": new_ver.call_to_action,
                "hashtags": new_ver.hashtags,
            },
        )
        await db.commit()

    await db.refresh(asset)
    return asset


async def reject_asset(
    *,
    db: AsyncSession,
    client_id: uuid.UUID,
    asset_id: uuid.UUID,
    notes: str,
    wf_service: WorkflowService | None = None,
) -> Asset:
    asset, ver = await _load_asset_and_version(db, client_id, asset_id)
    db.add(
        Review(
            client_id=client_id,
            asset_id=asset.id,
            asset_version_id=ver.id,
            decision="rejected",
            operator="operator",
            edit_distance=0.0,
            notes=notes,
        )
    )
    asset.status = "rejected"
    await db.commit()

    svc = wf_service or WorkflowService()
    run = await db.get(WorkflowRun, asset.workflow_run_id) if asset.workflow_run_id else None
    if run is not None and run.status == "waiting_approval":
        await svc.resume_run(run_id=run.id, client_id=client_id, decision={"action": "reject"})
    await db.refresh(asset)
    return asset


async def regenerate_asset(
    *,
    db: AsyncSession,
    client_id: uuid.UUID,
    asset_id: uuid.UUID,
    feedback_text: str,
    source: str = "operator",
    wf_service: WorkflowService | None = None,
    harness: AgentHarness | None = None,
) -> dict:
    feedback_text = feedback_text.strip()
    if not feedback_text:
        raise HTTPException(status_code=422, detail="Enter feedback for this draft.")
    asset, prev_ver = await _load_asset_and_version(db, client_id, asset_id)
    unchanged_message = "No visible changes were generated. Add more specific feedback or edit the draft directly."
    if asset.regen_count >= settings.max_regenerations_per_asset:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Max regenerations ({settings.max_regenerations_per_asset}) reached for this asset.",
        )

    fb = Feedback(
        client_id=client_id,
        level="asset",
        target_type="asset",
        target_id=asset.id,
        source=source,
        raw_text=feedback_text,
        status="pending",
    )
    db.add(fb)
    await db.commit()
    await db.refresh(fb)

    svc = wf_service or WorkflowService(harness=harness)
    # Record the draft-scoped feedback before generating its revision.
    fb_run = await svc.start_run(
        db=db,
        client_id=client_id,
        workflow_name="feedback",
        campaign_id=asset.campaign_id,
        input_payload={
            "feedback_id": str(fb.id),
            "raw_text": feedback_text,
            "asset_id": str(asset.id),
            "campaign_id": str(asset.campaign_id) if asset.campaign_id else None,
        },
        idempotency_key=f"feedback:{fb.id}",
        run_inline=True,
    )
    if fb_run.status != "completed":
        raise HTTPException(status_code=409, detail=fb_run.error or "Feedback could not be processed")
    run = await db.get(WorkflowRun, asset.workflow_run_id) if asset.workflow_run_id else None
    if run is not None and run.status == "waiting_approval":
        resumed = await svc.resume_run(
            run_id=run.id,
            client_id=client_id,
            decision={"action": "regenerate", "feedback": feedback_text, "feedback_id": str(fb.id)},
        )
        if resumed.status not in {"completed", "waiting_approval"}:
            raise HTTPException(status_code=409, detail=resumed.error or "The draft could not be revised")
    else:
        # Standalone regeneration for seeded or previously completed assets
        h = harness or AgentHarness()
        creator = ContentCreatorAgent(h)
        evaluator = QualityEvaluatorAgent(h)
        ctx = await h.build_context(db, client_id, asset.title)
        draft_obj, pv = await creator.generate(
            db=db,
            client_id=client_id,
            run_id=fb_run.id,
            service=asset.service,
            asset_type=asset.asset_type,
            channel=asset.channel,
            brief=f"Revise the existing draft titled '{asset.title}'.",
            context=ctx,
            feedback_instruction=feedback_text,
            previous_body=prev_ver.body,
        )
        if revision_matches(draft_obj, asset, prev_ver):
            raise HTTPException(status_code=422, detail=unchanged_message)
        det, llm_eval = await evaluator.evaluate(
            db=db,
            client_id=client_id,
            run_id=fb_run.id,
            draft=draft_obj.model_dump(),
            channel=asset.channel,
            brand_profile=ctx["brand_profile"],
            kb_chunks=ctx["retrieved_knowledge"],
            source_brief=(run.input_payload or {}).get("source_brief") if run else None,
            feedback_instruction=feedback_text,
        )
        client = await db.get(Client, client_id)
        decision = decide_policy(
            autonomy_policy=client.autonomy_policy if client else "review_by_exception",
            det_result=det,
            llm_eval=llm_eval,
            regen_count=asset.regen_count + 1,
            max_regens=settings.max_regenerations_per_asset,
        )
        locked_asset = (
            await db.execute(select(Asset).where(Asset.id == asset.id).with_for_update())
        ).scalar_one()
        max_ver = int(
            (
                await db.execute(
                    select(func.coalesce(func.max(AssetVersion.version), 0)).where(
                        AssetVersion.asset_id == locked_asset.id
                    )
                )
            ).scalar_one()
            or 0
        )
        new_ver = AssetVersion(
            client_id=client_id,
            asset_id=locked_asset.id,
            version=max_ver + 1,
            hook_variants=draft_obj.hook_variants,
            selected_hook=draft_obj.hook_variants[0] if draft_obj.hook_variants else None,
            body=draft_obj.body,
            call_to_action=draft_obj.call_to_action,
            hashtags=draft_obj.hashtags,
            parent_version_id=locked_asset.current_version_id or prev_ver.id,
            feedback_id=fb.id,
            created_by="agent",
            prompt_version=pv,
            deterministic_checks=det.model_dump(),
            quality_scores=llm_eval.model_dump(),
            gate_decision=decision.action,
            gate_reasons=decision.reasons,
        )
        db.add(new_ver)
        await db.flush()
        locked_asset.current_version_id = new_ver.id
        locked_asset.title = draft_obj.title[:240]
        locked_asset.regen_count += 1
        locked_asset.status = "in_review"
        asset = locked_asset
        if decision.action == "auto_approve":
            await enqueue_outbox(
                db=db,
                client_id=client_id,
                asset=asset,
                version=new_ver,
                channel=asset.channel,
                payload={
                    "title": asset.title,
                    "hook": new_ver.selected_hook or "",
                    "body": new_ver.body,
                    "cta": new_ver.call_to_action,
                    "hashtags": new_ver.hashtags,
                },
            )
        await db.commit()

    await db.refresh(asset)
    if asset.current_version_id == prev_ver.id:
        raise HTTPException(status_code=422, detail=unchanged_message)
    current = await db.get(AssetVersion, asset.current_version_id)
    return {
        "asset_id": str(asset.id),
        "status": asset.status,
        "regen_count": asset.regen_count,
        "current_version_id": str(asset.current_version_id),
        "version": current.version if current else None,
        "feedback_id": str(fb.id),
        "brand_rule_proposal_id": None,
    }
