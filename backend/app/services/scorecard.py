import uuid
from datetime import date, datetime, timezone
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.asset import Review
from app.models.campaign import Campaign
from app.models.feedback import Metric
from app.schemas.campaign import KPIProgress, ScorecardRead


async def compute_campaign_scorecard(db: AsyncSession, campaign: Campaign) -> ScorecardRead:
    today = datetime.now(timezone.utc).date()
    starts = campaign.starts_on or today
    ends = campaign.ends_on or (starts.fromordinal(starts.toordinal() + 30))
    total_days = max(1, (ends - starts).days)
    elapsed_days = max(0, min(total_days, (today - starts).days))
    elapsed_pct = round((elapsed_days / total_days) * 100.0, 1)

    metrics_res = await db.execute(
        select(Metric.name, Metric.category, func.sum(Metric.value))
        .where(Metric.client_id == campaign.client_id, Metric.campaign_id == campaign.id)
        .group_by(Metric.name, Metric.category)
    )
    totals: dict[str, float] = {}
    vanity: dict[str, float] = {}
    for name, category, val in metrics_res.all():
        fval = float(val or 0.0)
        totals[name] = fval
        if category == "vanity":
            vanity[name] = fval

    # Voice drift = average normalized operator edit distance for this client
    drift_res = await db.execute(
        select(func.avg(Review.edit_distance)).where(Review.client_id == campaign.client_id)
    )
    avg_drift = round(float(drift_res.scalar_one() or 0.0), 3)

    kpi_rows: list[KPIProgress] = []
    outcome_attainments: list[float] = []
    fraction = max(0.05, elapsed_days / total_days)

    for raw in campaign.kpis or []:
        metric_name = raw.get("metric", "leads")
        target = float(raw.get("target", 10.0) or 10.0)
        baseline = float(raw.get("baseline", 0.0) or 0.0)
        category = raw.get("category", "outcome")
        actual = totals.get(metric_name, 0.0)
        prorated = round(max(0.1, target * fraction), 2)
        attainment = round((actual / prorated) * 100.0, 1)
        kpi_rows.append(
            KPIProgress(
                metric=metric_name,
                category=category,
                actual=actual,
                target=target,
                prorated_target=prorated,
                baseline=baseline,
                attainment_pct=attainment,
            )
        )
        if category == "outcome":
            outcome_attainments.append(attainment)

    if elapsed_pct < 25.0 and not outcome_attainments:
        verdict = "too_early"
        summary = f"Campaign is {elapsed_pct}% elapsed; gathering initial outcome signal."
    elif elapsed_pct < 25.0 and all(a == 0.0 for a in outcome_attainments):
        verdict = "too_early"
        summary = f"Only {elapsed_pct}% of campaign window elapsed; too early to judge final outcomes."
    else:
        avg_att = sum(outcome_attainments) / max(1, len(outcome_attainments)) if outcome_attainments else 100.0
        if avg_att >= 115.0:
            verdict = "exceeding"
            summary = f"Outcome KPIs are averaging {avg_att:.0f}% of time-prorated targets."
        elif avg_att >= 80.0:
            verdict = "on_track"
            summary = f"Outcome KPIs are tracking at {avg_att:.0f}% of time-prorated pace."
        else:
            verdict = "underperforming"
            summary = f"Outcome KPIs are at {avg_att:.0f}% of prorated pace; strategist replanning recommended."

    return ScorecardRead(
        campaign_id=campaign.id,
        campaign_name=campaign.name,
        verdict=verdict,  # type: ignore[arg-type]
        summary=summary,
        elapsed_pct=elapsed_pct,
        kpis=kpi_rows,
        vanity_metrics=vanity,
        voice_drift_avg_edit_distance=avg_drift,
    )
