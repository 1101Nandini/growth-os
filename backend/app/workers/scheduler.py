import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.logging import get_logger
from app.integrations.email import email_sender
from app.integrations.metrics import metrics_source
from app.models.asset import Asset, AssetVersion
from app.models.brand import BrandProfile
from app.models.campaign import Campaign
from app.models.client import Client
from app.models.feedback import Metric
from app.models.lead import Lead
from app.services.publishing import process_pending_outbox, reconcile_uncertain_outbox
from app.workflows.recovery import recover_stale_runs
from app.workflows.service import WorkflowService

logger = get_logger(__name__)


async def run_growth_cycle(db: AsyncSession, *, client_id: uuid.UUID | None = None) -> dict:
    """Queue each growth track once per onboarded client per UTC ISO week."""
    today = datetime.now(timezone.utc).date()
    year, week, _ = today.isocalendar()
    week_key = f"{year}-W{week:02d}"
    stmt = (
        select(Campaign.client_id, Campaign.id, Campaign.goal, Campaign.plan)
        .join(Client, Client.id == Campaign.client_id)
        .where(
            Client.status == "active",
            Campaign.status == "active",
            (Campaign.starts_on.is_(None) | (Campaign.starts_on <= today)),
            (Campaign.ends_on.is_(None) | (Campaign.ends_on >= today)),
            select(BrandProfile.id).where(
                BrandProfile.client_id == Client.id, BrandProfile.is_active.is_(True)
            ).exists(),
        )
        .order_by(Campaign.client_id, Campaign.created_at.desc(), Campaign.id)
    )
    if client_id is not None:
        stmt = stmt.where(Campaign.client_id == client_id)

    campaigns = {}
    for tenant_id, campaign_id, goal, plan in await db.execute(stmt):
        campaigns.setdefault(tenant_id, (campaign_id, goal, plan))
    service = WorkflowService()
    runs = []
    failures = []
    for tenant_id, (campaign_id, goal, plan) in campaigns.items():
        slots = (plan or {}).get("content_slots") or []
        slot = slots[(week - 1) % len(slots)] if slots else {}
        topic = slot.get("topic") or goal
        tracks = {
            "content": {"service": "content", "channel": "blog", "asset_type": "blog", "brief": topic},
            "personal_brand": {
                "service": "personal_brand", "channel": "linkedin", "asset_type": "linkedin_post",
                "brief": f"Share a first-person lesson for the founder's audience about {topic}",
            },
            "lead_generation": {},
        }
        for workflow_name, payload in tracks.items():
            try:
                run = await service.start_run(
                    db=db, client_id=tenant_id, campaign_id=campaign_id, workflow_name=workflow_name,
                    input_payload=payload, idempotency_key=f"growth:{week_key}:{workflow_name}", run_inline=False,
                )
                runs.append({"id": str(run.id), "workflow": workflow_name, "status": run.status})
            except Exception:
                await db.rollback()
                failures.append({"client_id": str(tenant_id), "workflow": workflow_name})
                logger.exception("growth_cycle_dispatch_failed", client_id=str(tenant_id), workflow=workflow_name)
    return {"week": week_key, "eligible_clients": len(campaigns), "runs": runs, "failures": failures}


async def run_publish_tick(db: AsyncSession) -> dict:
    return await process_pending_outbox(db)


async def run_reconcile_tick(db: AsyncSession) -> dict:
    return await reconcile_uncertain_outbox(db)


async def run_recovery_tick(db: AsyncSession) -> dict:
    recovered = await recover_stale_runs(db)
    return {"recovered_run_ids": recovered}


async def run_followup_tick(db: AsyncSession) -> dict:
    now = datetime.now(timezone.utc)
    leads = list(
        (
            await db.execute(
                select(Lead).where(
                    Lead.status == "contacted",
                    Lead.followup_step < 2,
                    Lead.next_followup_at <= now,
                )
            )
        ).scalars().all()
    )
    sent = 0
    for lead in leads:
        if not lead.email:
            continue
        res = await email_sender.send(
            idempotency_key=f"followup:{lead.id}:step:{lead.followup_step + 1}",
            to_email=lead.email,
            subject="Following up on my note",
            body=f"Hi {lead.full_name.split()[0]}, circling back briefly — happy to share a quick overview if helpful.",
        )
        if res.status == "sent":
            lead.followup_step += 1
            lead.next_followup_at = (now + timedelta(days=4)) if lead.followup_step < 2 else None
            sent += 1
    await db.commit()
    return {"followups_sent": sent}


async def run_metrics_ingest_tick(db: AsyncSession) -> dict:
    clients = {c.id: c.slug for c in (await db.execute(select(Client))).scalars().all()}
    assets = list(
        (
            await db.execute(
                select(Asset).where(Asset.status == "published").order_by(Asset.published_at.desc()).limit(30)
            )
        ).scalars().all()
    )
    now = datetime.now(timezone.utc)
    inserted = 0
    for asset in assets:
        ver = await db.get(AssetVersion, asset.current_version_id) if asset.current_version_id else None
        hook = (ver.selected_hook or "") if ver else ""
        rows = await metrics_source.fetch_asset_metrics(
            client_slug=clients.get(asset.client_id, "client"),
            asset_id=str(asset.id),
            hook_text=hook,
        )
        for row in rows:
            db.add(
                Metric(
                    client_id=asset.client_id,
                    campaign_id=asset.campaign_id,
                    asset_id=asset.id,
                    name=row["name"],
                    category=row["category"],
                    value=row["value"],
                    captured_at=now,
                )
            )
            inserted += 1
    await db.commit()
    return {"metrics_ingested": inserted}


async def run_weekly_insights_tick(db: AsyncSession) -> dict:
    client_ids = (await db.scalars(select(BrandProfile.client_id).join(Client).where(
        Client.status == "active", BrandProfile.is_active.is_(True)
    ).distinct())).all()
    svc = WorkflowService()
    runs_started = 0
    year, week, _ = datetime.now(timezone.utc).date().isocalendar()
    week_key = f"{year}-W{week:02d}"
    for client_id in client_ids:
        await svc.start_run(
            db=db,
            client_id=client_id,
            workflow_name="insights",
            input_payload={"week_label": week_key},
            idempotency_key=f"insights:{client_id}:{week_key}",
            run_inline=False,
        )
        runs_started += 1
    return {"insights_runs": runs_started}
