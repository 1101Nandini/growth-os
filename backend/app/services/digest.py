import uuid
from datetime import datetime, timezone
from jinja2 import BaseLoader, Environment
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import magic_links
from app.models.asset import Asset, AssetVersion
from app.models.brand import BrandKit
from app.models.campaign import Campaign
from app.models.client import Client
from app.models.feedback import Digest, Insight
from app.models.lead import Lead
from app.services.scorecard import compute_campaign_scorecard

_DIGEST_TEMPLATE = Environment(loader=BaseLoader(), autoescape=True).from_string(
    r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{{ client_name }} — Weekly Growth Digest</title>
<style>
  :root { --primary: {{ primary_color }}; --accent: {{ accent_color }}; }
  body { margin: 0; font-family: {{ font_family }}, system-ui, sans-serif; background: #f8fafc; color: #0f172a; }
  .banner { background: var(--primary); color: #fff; padding: 28px 24px; }
  .wrap { max-width: 820px; margin: 0 auto; padding: 24px; }
  .brand-row { display: flex; align-items: center; gap: 14px; }
  .brand-row img { height: 40px; width: 40px; border-radius: 8px; background: #fff; padding: 4px; }
  .badge { display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; background: var(--accent); color: #0f172a; }
  .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px; margin-bottom: 16px; }
  .muted { color: #64748b; font-size: 13px; }
  .btn { border: 1px solid #cbd5e1; background: #fff; padding: 6px 12px; border-radius: 8px; cursor: pointer; font-size: 13px; margin-right: 6px; }
  .btn:hover { background: #f1f5f9; }
  input[type=text] { width: 100%; padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 8px; margin-top: 8px; box-sizing: border-box; }
</style>
</head>
<body>
  <div class="banner">
    <div class="wrap" style="padding:0;">
      <div class="brand-row">
        <img src="{{ logo_url }}" alt="{{ client_name }}" />
        <div>
          <div style="font-size:12px; opacity:0.8; letter-spacing:1px;">WEEKLY EXECUTIVE DIGEST · {{ week_label }}</div>
          <h1 style="margin:2px 0 0; font-size:22px;">{{ client_name }}</h1>
          {% if tagline %}<div style="font-size:13px; opacity:0.85;">{{ tagline }}</div>{% endif %}
        </div>
      </div>
    </div>
  </div>

  <div class="wrap">
    {% if scorecards %}
    <div class="card">
      <div class="muted">CAMPAIGN SCORECARD VERDICT</div>
      {% for sc in scorecards %}
      <div style="margin-top:8px;">
        <span class="badge">{{ sc.verdict | upper }}</span>
        <strong style="margin-left:8px;">{{ sc.campaign_name }}</strong>
        <p style="margin:6px 0 0;">{{ sc.summary }} ({{ sc.elapsed_pct }}% elapsed)</p>
      </div>
      {% endfor %}
    </div>
    {% endif %}

    <div class="card">
      <h2 style="margin-top:0; font-size:17px;">Recent &amp; Scheduled Content</h2>
      {% for a in assets %}
      <div style="border-top:1px solid #e2e8f0; padding-top:14px; margin-top:14px;">
        <div class="muted">{{ a.channel | upper }} · {{ a.status | upper }}</div>
        <strong>{{ a.title }}</strong>
        <p style="white-space:pre-wrap; font-size:14px;">{{ a.body }}</p>
        <div>
          <button class="btn" onclick="sendFb('{{ a.id }}', 'up')">👍 Looks great</button>
          <button class="btn" onclick="sendFb('{{ a.id }}', 'down')">👎 Off-tone</button>
          <button class="btn" onclick="sendFb('{{ a.id }}', 'regenerate')">↻ Regenerate</button>
          <input type="text" id="note-{{ a.id }}" placeholder="Optional 1-line note (e.g. 'Too promotional, avoid emojis')" />
        </div>
        <div id="status-{{ a.id }}" class="muted" style="margin-top:6px;"></div>
      </div>
      {% endfor %}
    </div>

    <div class="card">
      <h2 style="margin-top:0; font-size:17px;">Hot Leads Ready for Intro</h2>
      {% if hot_leads %}
      <ul>
        {% for lead in hot_leads %}
        <li><strong>{{ lead.full_name }}</strong> — {{ lead.title }} at {{ lead.company }} (Score: {{ lead.score }}/100)</li>
        {% endfor %}
      </ul>
      {% else %}
      <p class="muted">No hot replies yet this week.</p>
      {% endif %}
    </div>

    <div class="card">
      <h2 style="margin-top:0; font-size:17px;">What Growth OS Learned This Week</h2>
      {% for ins in insights %}
      <p style="margin:6px 0;">• <strong>[{{ ins.kind }}]</strong> {{ ins.statement }}</p>
      {% endfor %}
    </div>
  </div>

<script>
async function sendFb(assetId, vote) {
  const noteEl = document.getElementById('note-' + assetId);
  const note = noteEl ? noteEl.value : '';
  const el = document.getElementById('status-' + assetId);
  const card = el ? el.parentElement : null;
  const buttons = card ? Array.from(card.querySelectorAll('button.btn')) : [];
  buttons.forEach((b) => { b.disabled = true; });
  el.textContent = 'Submitting...';
  try {
    const endpoint = window.location.pathname.replace(/\/$/, '') + '/feedback';
    const res = await fetch(endpoint, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({asset_id: assetId, vote: vote, note: note || null})
    });
    const text = await res.text();
    let data = {};
    try { data = JSON.parse(text); } catch { data = {detail: text}; }
    el.textContent = res.ok
      ? (data.message || ('Recorded (' + data.status + ')'))
      : (data.detail || ('Error ' + res.status));
  } catch (err) {
    el.textContent = 'Request failed: ' + err;
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
  }
}
</script>
</body>
</html>"""
)


async def generate_client_digest(db: AsyncSession, client_id: uuid.UUID, week_label: str | None = None) -> Digest:
    client = await db.get(Client, client_id)
    assert client is not None
    kit = (await db.execute(select(BrandKit).where(BrandKit.client_id == client_id))).scalar_one_or_none()
    campaigns = list((await db.execute(select(Campaign).where(Campaign.client_id == client_id))).scalars().all())
    scorecards = [(await compute_campaign_scorecard(db, c)).model_dump(mode="json") for c in campaigns[:3]]

    assets_rows = list(
        (
            await db.execute(
                select(Asset)
                .where(Asset.client_id == client_id, Asset.service.in_(["content", "personal_brand"]))
                .order_by(Asset.created_at.desc())
                .limit(5)
            )
        ).scalars().all()
    )
    assets_data = []
    for a in assets_rows:
        ver = await db.get(AssetVersion, a.current_version_id) if a.current_version_id else None
        assets_data.append(
            {
                "id": str(a.id),
                "title": a.title,
                "channel": a.channel,
                "status": a.status,
                "body": ver.body if ver else "",
            }
        )

    hot_leads = list(
        (
            await db.execute(
                select(Lead)
                .where(Lead.client_id == client_id, Lead.status.in_(["hot", "meeting_booked"]))
                .order_by(Lead.score.desc())
                .limit(5)
            )
        ).scalars().all()
    )
    insights = list(
        (
            await db.execute(
                select(Insight).where(Insight.client_id == client_id, Insight.is_active.is_(True)).limit(5)
            )
        ).scalars().all()
    )

    now = datetime.now(timezone.utc)
    year, week, _ = now.date().isocalendar()
    label = week_label or f"{year}-W{week:02d}"
    digest_id = uuid.uuid4()
    token = magic_links.sign(client_id=client_id, digest_id=digest_id)
    payload = {
        "client_name": client.name,
        "week_label": label,
        "logo_url": kit.logo_url if kit else f"/api/v1/admin/logos/{client.slug}.svg",
        "primary_color": kit.primary_color if kit else "#0f172a",
        "accent_color": kit.accent_color if kit else "#38bdf8",
        "font_family": kit.font_family if kit else "Inter",
        "tagline": kit.tagline if kit else None,
        "scorecards": scorecards,
        "assets": assets_data,
        "hot_leads": [
            {"id": str(l.id), "full_name": l.full_name, "title": l.title, "company": l.company, "score": l.score}
            for l in hot_leads
        ],
        "insights": [{"kind": i.kind, "statement": i.statement} for i in insights],
    }

    digest = Digest(
        id=digest_id,
        client_id=client_id,
        week_label=label,
        payload=payload,
        magic_token=token,
        magic_token_hash=magic_links.hash_token(token),
    )
    db.add(digest)
    await db.commit()
    await db.refresh(digest)
    return digest


def render_digest_html(digest: Digest) -> str:
    p = digest.payload or {}
    raw_logo = str(p.get("logo_url") or "/api/v1/admin/logos/default.svg")
    if raw_logo.startswith("/api/v1/admin/logos/"):
        logo_src = "../admin/logos/" + raw_logo.split("/api/v1/admin/logos/", 1)[1]
    else:
        logo_src = raw_logo
    return _DIGEST_TEMPLATE.render(
        client_name=p.get("client_name", "Growth OS Client"),
        week_label=digest.week_label,
        logo_url=logo_src,
        primary_color=p.get("primary_color", "#0f172a"),
        accent_color=p.get("accent_color", "#38bdf8"),
        font_family=p.get("font_family", "Inter"),
        tagline=p.get("tagline"),
        scorecards=p.get("scorecards", []),
        assets=p.get("assets", []),
        hot_leads=p.get("hot_leads", []),
        insights=p.get("insights", []),
        token=digest.magic_token,
    )
