'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useState } from 'react';
import { BarChart3, CheckCircle2, ChevronDown, FileText, Flame, LogOut, MessageSquarePlus, RefreshCw, Sparkles, ThumbsDown, ThumbsUp } from 'lucide-react';

import { SideLayout, sideLink } from '@/components/SideLayout';

interface PortalPayload {
  client: {
    id: string;
    name: string;
    slug: string;
    industry: string | null;
    autonomy_policy: string;
    status: string;
  };
  brand_kit: {
    logo_url: string;
    primary_color: string;
    secondary_color: string;
    accent_color: string;
    tagline: string | null;
    founder_name: string | null;
    founder_title: string | null;
  };
  brand_profile: {
    version: number;
    tone: string;
    voice_rules: string[];
    content_pillars: string[];
    positioning: string | null;
    proof_points: string[];
  };
  engines: {
    content_marketing: { active: boolean; published_count: number; scheduled_count: number };
    personal_brand: { active: boolean; posts_count: number };
    lead_generation: { active: boolean; hot_leads_count: number; contacted_count: number };
  };
  scorecards: Array<{
    campaign_id: string;
    campaign_name: string;
    verdict: string;
    summary: string;
    elapsed_pct: number;
    kpis: Array<{ metric: string; category: string; actual: number; target: number; attainment_pct: number }>;
  }>;
  assets: Array<{
    id: string;
    title: string;
    service: string;
    channel: string;
    status: string;
    version: number;
    body: string;
    selected_hook: string | null;
    created_at: string;
  }>;
  hot_leads: Array<{
    id: string;
    full_name: string;
    title: string;
    company: string;
    score: number;
    status: string;
    summary?: string;
  }>;
  insights: Array<{ id: string; kind: string; statement: string; confidence: number }>;
  pending_proposals_count: number;
}

export default function ClientExecutivePortalPage() {
  const router = useRouter();
  const [data, setData] = useState<PortalPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [assetMsg, setAssetMsg] = useState<Record<string, string>>({});
  const [directive, setDirective] = useState('');
  const [directiveMsg, setDirectiveMsg] = useState<string | null>(null);
  const [portalNotice, setPortalNotice] = useState<{ text: string; error?: boolean } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadPortal = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setLoadError('');
    try {
      const res = await fetch('/api/portal-proxy/me', { cache: 'no-store' });
      if (res.status === 401) {
        router.replace('/login');
        return;
      }
      if (!res.ok) throw new Error(`Failed (${res.status})`);
      setData(await res.json());
    } catch {
      if (!silent) setLoadError('Your portal could not be loaded.');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    loadPortal();
  }, [loadPortal]);

  async function handleAssetVote(assetId: string, vote: 'up' | 'down' | 'regenerate') {
    setBusyId(assetId);
    setPortalNotice(null);
    setAssetMsg((m) => ({ ...m, [assetId]: 'Sending...' }));
    try {
      const res = await fetch(`/api/portal-proxy/assets/${assetId}/feedback`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ vote, note: notes[assetId] || null }),
      });
      const json = await res.json();
      if (!res.ok) {
        const errMsg = json.detail || `Feedback failed (${res.status})`;
        setAssetMsg((m) => ({ ...m, [assetId]: errMsg }));
        setPortalNotice({ text: errMsg, error: true });
        return;
      }
      const okMsg =
        json.message ||
        (json.status === 'regenerated' || json.status === 'regeneration_queued'
          ? 'Feedback recorded — generating a revised draft for your review queue.'
          : 'Thank you — feedback recorded.');
      setAssetMsg((m) => ({ ...m, [assetId]: okMsg }));
      setPortalNotice({ text: okMsg });
      await loadPortal(true);
    } catch {
      const errMsg = 'Could not submit feedback right now.';
      setAssetMsg((m) => ({ ...m, [assetId]: errMsg }));
      setPortalNotice({ text: errMsg, error: true });
    } finally {
      setBusyId(null);
    }
  }

  async function handleDirective(e: React.FormEvent) {
    e.preventDefault();
    if (!directive.trim()) return;
    setBusyId('directive');
    setPortalNotice(null);
    try {
      const res = await fetch('/api/portal-proxy/feedback', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ raw_text: directive }),
      });
      const json = await res.json();
      if (!res.ok) {
        const errMsg = json.detail || `Could not send feedback (${res.status})`;
        setDirectiveMsg(errMsg);
        setPortalNotice({ text: errMsg, error: true });
        return;
      }
      setDirective('');
      const okMsg = json.brand_rule_proposal_id
        ? 'Note received — our Growth OS team has queued your standing brand rule proposal.'
        : 'Note received and applied to your upcoming plan.';
      setDirectiveMsg(okMsg);
      setPortalNotice({ text: okMsg });
      await loadPortal(true);
    } catch {
      const errMsg = 'Could not send feedback right now.';
      setDirectiveMsg(errMsg);
      setPortalNotice({ text: errMsg, error: true });
    } finally {
      setBusyId(null);
    }
  }

  async function handleLogout() {
    await fetch('/api/auth/logout', { method: 'POST' });
    router.push('/login');
  }

  if (loadError && !data) {
    return <div className="grid min-h-screen place-items-center px-4 text-center text-sm text-slate-700">
      <div role="alert">{loadError} <button onClick={() => loadPortal()} className="font-semibold underline">Retry</button></div>
    </div>;
  }

  if (loading || !data) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-sm text-slate-500">
        Loading your Growth OS executive portal...
      </div>
    );
  }

  const { client, brand_kit, brand_profile, engines, scorecards, assets, hot_leads, insights } = data;

  return (
    <SideLayout sidebar={<>
      <Link href="#overview" aria-label={client.name} title={client.name}
        className="mb-8 flex items-center justify-center gap-2 md:justify-start">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={brand_kit.logo_url?.startsWith('http') ? brand_kit.logo_url : `/api/public-logo/${client.slug}.svg`} alt="" className="size-8 shrink-0 rounded-lg" />
        <span className="hidden min-w-0 truncate text-sm font-semibold text-white md:inline">{client.name}</span>
      </Link>
      <nav aria-label="Client portal navigation" className="space-y-1">
        <Link href="#overview" className={sideLink()} aria-label="Overview" title="Overview"><BarChart3 className="size-4 shrink-0" aria-hidden="true" /><span className="hidden md:inline">Overview</span></Link>
        <Link href="#content" className={sideLink()} aria-label="Content" title="Content"><FileText className="size-4 shrink-0" aria-hidden="true" /><span className="hidden md:inline">Content</span></Link>
        <Link href="#leads" className={sideLink()} aria-label="Leads" title="Leads"><Flame className="size-4 shrink-0" aria-hidden="true" /><span className="hidden md:inline">Leads</span></Link>
        <Link href="#feedback" className={sideLink()} aria-label="Feedback" title="Feedback"><MessageSquarePlus className="size-4 shrink-0" aria-hidden="true" /><span className="hidden md:inline">Feedback</span></Link>
      </nav>
      <div className="mt-auto border-t border-white/10 pt-3">
        <button onClick={handleLogout} className={`${sideLink()} w-full`} aria-label="Sign out" title="Sign out">
          <LogOut className="size-4 shrink-0" aria-hidden="true" /><span className="hidden md:inline">Sign out</span>
        </button>
      </div>
    </>}>
      <div className="space-y-6">
        <header id="overview" className="scroll-mt-6 border-l-4 pl-4" style={{ borderColor: brand_kit.accent_color }}>
          <h1 className="text-2xl font-bold tracking-tight text-slate-950 sm:text-3xl">{client.name}</h1>
          <p className="mt-1 text-sm text-slate-600">{brand_kit.tagline || brand_profile.positioning}</p>
        </header>
        {portalNotice && (
          <p
            role={portalNotice.error ? 'alert' : 'status'}
            className={`rounded-lg border px-4 py-2.5 text-sm ${
              portalNotice.error
                ? 'border-red-200 bg-red-50 text-red-900'
                : 'border-emerald-200 bg-emerald-50 text-emerald-900'
            }`}
          >
            {portalNotice.text}
          </p>
        )}
        {/* 3 Managed Engines Status */}
        <div className="grid md:grid-cols-3 gap-4">
          <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
            <div className="flex items-center justify-between text-xs font-semibold text-emerald-700">
              <span>Content marketing</span>
              <CheckCircle2 className="w-4 h-4" />
            </div>
            <div className="text-2xl font-bold text-slate-900 mt-1">
              {engines.content_marketing.published_count} published
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {engines.content_marketing.scheduled_count} scheduled
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
            <div className="flex items-center justify-between text-xs font-semibold text-sky-700">
              <span>Founder content</span>
              <Sparkles className="w-4 h-4" />
            </div>
            <div className="text-2xl font-bold text-slate-900 mt-1">
              {engines.personal_brand.posts_count} founder posts
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {brand_kit.founder_name ? `Written for ${brand_kit.founder_name}` : 'Founder posts'}
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
            <div className="flex items-center justify-between text-xs font-semibold text-amber-700">
              <span>Qualified leads</span>
              <Flame className="w-4 h-4" />
            </div>
            <div className="text-2xl font-bold text-slate-900 mt-1">
              {engines.lead_generation.hot_leads_count} hot leads
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {engines.lead_generation.contacted_count} active sequences
            </div>
          </div>
        </div>

        {/* Campaign Scorecards */}
        {scorecards.length > 0 && (
          <section className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
            <h2 className="font-bold text-slate-900 mb-3">Campaign performance</h2>
            <div className="space-y-4">
              {scorecards.map((sc) => (
                <div key={sc.campaign_id} className="border border-slate-200 rounded-lg p-4 bg-slate-50">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="px-2.5 py-0.5 rounded-full text-xs font-bold uppercase bg-slate-900 text-white mr-2">
                        {sc.verdict}
                      </span>
                      <span className="font-semibold text-slate-900">{sc.campaign_name}</span>
                    </div>
                    <span className="text-xs text-slate-500">{sc.elapsed_pct}% of campaign window</span>
                  </div>
                  <p className="text-sm text-slate-600 mt-1.5">{sc.summary}</p>
                  <div className="grid sm:grid-cols-3 gap-3 mt-3">
                    {sc.kpis.map((k) => (
                      <div key={k.metric} className="bg-white border border-slate-200 rounded-lg p-2.5 text-xs">
                        <div className="text-slate-500 uppercase">{k.metric.replace(/_/g, ' ')}</div>
                        <div className="text-lg font-bold text-slate-900">
                          {k.actual} <span className="text-xs font-normal text-slate-400">/ {k.target}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        <div className="grid lg:grid-cols-12 gap-6">
          {/* Content & Personal Brand Feed with 1-Tap Feedback */}
          <section id="content" className="scroll-mt-6 lg:col-span-7 bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-4">
            <h2 className="font-bold text-slate-900">Content</h2>
            {!assets.length && <p className="text-sm text-slate-500">No content yet.</p>}
            {assets.map((a) => (
              <details key={a.id} className="group rounded-lg border border-slate-200 p-3">
                <summary className="flex cursor-pointer list-none items-center gap-3 [&::-webkit-details-marker]:hidden">
                  <span className="min-w-0 flex-1 text-sm font-semibold text-slate-900">{a.title}</span>
                  <ChevronDown className="size-4 shrink-0 text-slate-500 transition-transform group-open:rotate-180" aria-hidden="true" />
                </summary>
                <div className="mt-2 flex flex-wrap items-center justify-between gap-1 text-xs text-slate-500">
                  <span className="uppercase font-semibold">
                    {a.service.replace('_', ' ')} · {a.channel} · v{a.version}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-800 font-medium">{a.status}</span>
                </div>
                <p className="my-3 whitespace-pre-wrap break-words text-sm text-slate-700">{a.body}</p>
                <div className="pt-2 border-t border-slate-100 space-y-2">
                  <div className="flex flex-wrap gap-2">
                    <button
                      disabled={busyId === a.id}
                      onClick={() => handleAssetVote(a.id, 'up')}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-300 text-xs hover:bg-slate-50"
                    >
                      <ThumbsUp className="w-3.5 h-3.5" /> Looks great
                    </button>
                    <button
                      disabled={busyId === a.id}
                      onClick={() => handleAssetVote(a.id, 'down')}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-300 text-xs hover:bg-slate-50"
                    >
                      <ThumbsDown className="w-3.5 h-3.5" /> Off-tone
                    </button>
                    <button
                      disabled={busyId === a.id}
                      onClick={() => handleAssetVote(a.id, 'regenerate')}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-sky-300 bg-sky-50 text-sky-800 text-xs hover:bg-sky-100"
                    >
                      <RefreshCw className="w-3.5 h-3.5" /> Regenerate
                    </button>
                  </div>
                  <input
                    value={notes[a.id] || ''}
                    onChange={(e) => setNotes({ ...notes, [a.id]: e.target.value })}
                    placeholder="Optional 1-line note (e.g. 'Too salesy, avoid emojis')"
                    className="w-full border border-slate-200 rounded px-2.5 py-1 text-xs"
                  />
                  {assetMsg[a.id] && <div className="text-xs text-emerald-700">{assetMsg[a.id]}</div>}
                </div>
              </details>
            ))}
          </section>

          {/* Right Column: Hot Leads + Insights + 1-Line Directive */}
          <div className="lg:col-span-5 space-y-6">
            <section id="leads" className="scroll-mt-6 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-2 font-bold text-slate-900">Qualified leads ({hot_leads.length})</h2>
              {hot_leads.length === 0 ? (
                <div className="text-xs text-slate-400">No hot replies yet this week.</div>
              ) : (
                <div className="space-y-2.5">
                  {hot_leads.map((l) => (
                    <div key={l.id} className="p-3 rounded-lg bg-emerald-50 border border-emerald-200">
                      <div className="flex justify-between items-center">
                        <span className="font-semibold text-sm text-slate-900">{l.full_name}</span>
                        <span className="text-xs font-bold text-emerald-800">{l.score}/100</span>
                      </div>
                      <div className="text-xs text-slate-600">
                        {l.title} · {l.company}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
              <h2 className="font-bold text-slate-900 mb-2">Campaign insights</h2>
              <div className="space-y-2">
                {insights.map((ins) => (
                  <div key={ins.id} className="p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-700">
                    <span className="font-bold uppercase text-slate-900 mr-1.5">[{ins.kind}]</span>
                    {ins.statement}
                  </div>
                ))}
              </div>
            </section>

            <section id="feedback" className="scroll-mt-6 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="font-bold text-slate-900 flex items-center gap-1.5 mb-1">
                <MessageSquarePlus className="w-4 h-4" /> Message your growth team
              </h2>
              <p className="text-xs text-slate-500 mb-3">
                Share a preference or campaign priority.
              </p>
              <form onSubmit={handleDirective} className="space-y-2">
                <input
                  value={directive}
                  onChange={(e) => setDirective(e.target.value)}
                  placeholder="e.g. 'Focus on hiring this month' or 'Never use exclamation marks'"
                  className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                />
                <button
                  disabled={busyId === 'directive'}
                  type="submit"
                  className="px-4 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800"
                >
                  Send feedback
                </button>
              </form>
              {directiveMsg && <div className="mt-2 text-xs text-emerald-700">{directiveMsg}</div>}
            </section>
          </div>
        </div>
      </div>
    </SideLayout>
  );
}
