import time
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.logging import get_logger
from app.integrations.email import email_sender
from app.integrations.publisher import social_publisher
from app.models.asset import Asset, AssetVersion
from app.models.lead import Lead
from app.models.outbox import OutboxEvent

logger = get_logger(__name__)

# Simple per-(client, channel) token bucket fallback (min interval between publishes)
_LAST_PUBLISH_TS: dict[str, float] = {}


def _allow_rate_limit(client_id: uuid.UUID, channel: str, min_interval_s: float = 0.2) -> bool:
    key = f"{client_id}:{channel}"
    now = time.monotonic()
    last = _LAST_PUBLISH_TS.get(key, 0.0)
    if now - last < min_interval_s:
        return False
    _LAST_PUBLISH_TS[key] = now
    return True


async def enqueue_outbox(
    *,
    db: AsyncSession,
    client_id: uuid.UUID,
    asset: Asset,
    version: AssetVersion,
    channel: str,
    payload: dict,
) -> OutboxEvent:
    """Persist asset scheduling + outbox event atomically in the same DB transaction."""
    idempotency_key = f"asset:{asset.id}:v:{version.id}"
    existing = await db.execute(select(OutboxEvent).where(OutboxEvent.idempotency_key == idempotency_key))
    found = existing.scalar_one_or_none()
    if found is not None:
        return found

    if channel == "email":
        lead = await db.get(Lead, asset.lead_id) if asset.lead_id else None
        if lead is None or lead.client_id != client_id or not lead.email or lead.status == "unsubscribed":
            raise ValueError("Outreach requires an eligible recipient")
        payload = {"to_email": lead.email, "subject": version.selected_hook or asset.title, "body": version.body}

    now = datetime.now(timezone.utc)
    asset.status = "scheduled"
    asset.scheduled_at = now
    event = OutboxEvent(
        client_id=client_id,
        asset_id=asset.id,
        asset_version_id=version.id,
        channel=channel,
        idempotency_key=idempotency_key,
        payload=payload,
        status="pending",
        attempts=0,
        next_retry_at=now,
        adapter_mode="MOCK",
    )
    db.add(event)
    await db.flush()
    return event


async def _record_delivery(db: AsyncSession, asset: Asset, external_id: str | None) -> None:
    now = datetime.now(timezone.utc)
    asset.status = "published"
    asset.published_at = now
    asset.external_id = external_id
    if asset.channel == "email" and asset.lead_id:
        lead = await db.get(Lead, asset.lead_id, with_for_update=True)
        if lead is not None and lead.status == "scored":
            lead.status = "contacted"
            lead.next_followup_at = now + timedelta(days=3)


async def process_pending_outbox(db: AsyncSession, *, batch_size: int = 20) -> dict[str, int]:
    now = datetime.now(timezone.utc)
    stmt = (
        select(OutboxEvent)
        .where(
            OutboxEvent.status.in_(["pending", "failed"]),
            OutboxEvent.next_retry_at <= now,
        )
        .order_by(OutboxEvent.next_retry_at.asc())
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )
    events = list((await db.execute(stmt)).scalars().all())
    stats = {"processed": 0, "sent": 0, "uncertain": 0, "failed": 0}

    for ev in events:
        if not _allow_rate_limit(ev.client_id, ev.channel):
            continue
        stats["processed"] += 1
        ev.attempts += 1

        asset = await db.get(Asset, ev.asset_id)
        if ev.channel == "email":
            lead = await db.get(Lead, asset.lead_id, with_for_update=True) if asset and asset.lead_id else None
            if lead is None or lead.status not in {"scored", "contacted"}:
                ev.status = "dead_letter"
                ev.last_error = "Recipient is no longer eligible for outreach"
                if asset is not None:
                    asset.status = "failed"
                stats["failed"] += 1
                continue
            res = await email_sender.send(
                idempotency_key=ev.idempotency_key,
                to_email=ev.payload.get("to_email", ""),
                subject=ev.payload.get("subject", "Quick question"),
                body=ev.payload.get("body", ""),
            )
            res_status = res.status
            ext_id = res.message_id
            err = res.error
        else:
            res_s = await social_publisher.publish(
                idempotency_key=ev.idempotency_key,
                channel=ev.channel,
                payload=ev.payload,
            )
            res_status = res_s.status
            ext_id = res_s.external_id
            err = res_s.error

        if res_status == "sent":
            ev.status = "sent"
            ev.external_id = ext_id
            ev.last_error = None
            if asset is not None:
                await _record_delivery(db, asset, ext_id)
            stats["sent"] += 1
        elif res_status == "uncertain":
            ev.status = "uncertain"
            ev.last_error = err
            stats["uncertain"] += 1
        else:
            ev.last_error = err
            if ev.attempts >= 3:
                ev.status = "dead_letter"
                if asset is not None:
                    asset.status = "failed"
            else:
                ev.status = "failed"
                ev.next_retry_at = now + timedelta(seconds=30 * ev.attempts)
            stats["failed"] += 1

    await db.commit()
    return stats


async def reconcile_uncertain_outbox(db: AsyncSession) -> dict[str, int]:
    """Check uncertain outbox events via adapter lookup before ever retrying a send."""
    stmt = (
        select(OutboxEvent)
        .where(OutboxEvent.status == "uncertain")
        .with_for_update(skip_locked=True)
    )
    events = list((await db.execute(stmt)).scalars().all())
    reconciled = {"checked": 0, "confirmed_sent": 0, "requeued": 0}
    for ev in events:
        reconciled["checked"] += 1
        if ev.channel == "email":
            found = await email_sender.lookup(idempotency_key=ev.idempotency_key)
            ext_id = found.message_id if found else None
        else:
            found_s = await social_publisher.lookup(idempotency_key=ev.idempotency_key)
            ext_id = found_s.external_id if found_s else None

        if ext_id:
            ev.status = "sent"
            ev.external_id = ext_id
            ev.last_error = None
            asset = await db.get(Asset, ev.asset_id)
            if asset is not None:
                await _record_delivery(db, asset, ext_id)
            reconciled["confirmed_sent"] += 1
        else:
            ev.status = "pending"
            ev.next_retry_at = datetime.now(timezone.utc)
            reconciled["requeued"] += 1

    await db.commit()
    return reconciled
