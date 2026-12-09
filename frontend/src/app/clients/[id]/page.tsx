'use client';

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, ChevronDown, ExternalLink, Play, Sparkles, UserPlus } from 'lucide-react';
import { AppShell } from '@/components/AppShell';
import { apiFetch, logoProxyUrl } from '@/lib/api';
import type {
  AssetItem,
  BrandKit,
  BrandProfile,
  BrandRuleProposal,
  Campaign,
  ClientSummary,
  LeadItem,
  Scorecard,
  WorkflowRunItem,
} from '@/lib/types';

const TRACKS = {
  content: { label: 'Content draft', tab: 'assets' },
  personal_brand: { label: 'Founder post', tab: 'assets' },
  lead_generation: { label: 'Lead search', tab: 'leads' },
} as const;
type GrowthTrack = keyof typeof TRACKS;

function runLabel(status: string) {
  return ({ pending: 'Queued', running: 'Running', waiting_approval: 'Needs approval', completed: 'Completed',
    paused_budget: 'Paused by budget', failed: 'Failed' } as Record<string, string>)[status] ?? status;
}

export default function ClientWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const [client, setClient] = useState<ClientSummary | null>(null);
  const [kit, setKit] = useState<BrandKit | null>(null);
  const [profiles, setProfiles] = useState<BrandProfile[]>([]);
  const [proposals, setProposals] = useState<BrandRuleProposal[]>([]);
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [scorecards, setScorecards] = useState<Record<string, Scorecard>>({});
  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [leads, setLeads] = useState<LeadItem[]>([]);
  const [insights, setInsights] = useState<Array<{ id: string; kind: string; statement: string; confidence: number }>>([]);
  const [tab, setTab] = useState<'campaigns' | 'assets' | 'leads' | 'insights'>('campaigns');

  const [brief, setBrief] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const [cycleMessage, setCycleMessage] = useState('');
  const [actionMessage, setActionMessage] = useState<{ text: string; error?: boolean } | null>(null);
  const [runs, setRuns] = useState<WorkflowRunItem[]>([]);
  const [loadError, setLoadError] = useState('');
  const [replyTarget, setReplyTarget] = useState<string | null>(null);
  const [replyBody, setReplyBody] = useState('');
  const [replyResult, setReplyResult] = useState<string | null>(null);
  const [editingBrand, setEditingBrand] = useState(false);
  const [brandForm, setBrandForm] = useState({
    logo_url: '',
    primary_color: '#0f172a',
    accent_color: '#38bdf8',
    tagline: '',
    founder_name: '',
    founder_title: '',
    tone: '',
    positioning: '',
    voice_rules_text: '',
    proof_points_text: '',
    banned_words_text: '',
    pillars_text: '',
    change_reason: 'Operator updated Brand Brain',
  });

  const loadAll = useCallback(async () => {
    const [allClients, k, profs, props, camps, asst, lds, ins] = await Promise.all([
      apiFetch<ClientSummary[]>('clients'),
      apiFetch<BrandKit>(`clients/${id}/brand-kit`).catch(() => null),
      apiFetch<BrandProfile[]>(`clients/${id}/brand-profile`),
      apiFetch<BrandRuleProposal[]>(`clients/${id}/brand-proposals`),
      apiFetch<Campaign[]>(`clients/${id}/campaigns`),
      apiFetch<AssetItem[]>(`clients/${id}/assets`),
      apiFetch<LeadItem[]>(`clients/${id}/leads`),
      apiFetch<Array<{ id: string; kind: string; statement: string; confidence: number }>>(`clients/${id}/insights`),
    ]);
    setClient(allClients.find((c) => c.id === id) || null);
    setKit(k);
    setProfiles(profs);
    setProposals(props);
    setCampaigns(camps);
    setAssets(asst);
    setLeads(lds);
    setInsights(ins);

    const scEntries = await Promise.all(
      camps.map(async (c) => [c.id, await apiFetch<Scorecard>(`clients/${id}/campaigns/${c.id}/scorecard`)] as const),
    );
    setScorecards(Object.fromEntries(scEntries));
    setLoadError('');
  }, [id]);

  const loadRuns = useCallback(async () => {
    const nextRuns = await apiFetch<WorkflowRunItem[]>(`workflows/runs?client_id=${id}`);
    setRuns(nextRuns);
    return nextRuns;
  }, [id]);

  useEffect(() => {
    loadRuns().then(loadAll).catch((error: Error) => setLoadError(error.message));
  }, [loadAll, loadRuns]);

  const hasActiveRuns = runs.some((run) => run.status === 'pending' || run.status === 'running');
  useEffect(() => {
    if (!hasActiveRuns) return;
    const timer = window.setTimeout(async () => {
      try {
        const updated = await loadRuns();
        const finished = runs.some((previous) =>
          (previous.status === 'pending' || previous.status === 'running') &&
          updated.some((run) => run.id === previous.id && run.status !== 'pending' && run.status !== 'running'),
        );
        if (finished) await loadAll();
      } catch (error) {
        setLoadError(String(error));
        setRuns((previous) => [...previous]);
      }
    }, 2000);
    return () => window.clearTimeout(timer);
  }, [hasActiveRuns, loadAll, loadRuns, runs]);

  async function queueCycle() {
    setBusy('cycle');
    setCycleMessage('');
    try {
      const cycle = await apiFetch<{ week: string; runs: unknown[]; failures: unknown[] }>(
        `clients/${id}/workflows/cycle`, { method: 'POST' },
      );
      setCycleMessage(`${cycle.week} · ${cycle.runs.length} workflow runs${
        cycle.failures.length ? ` · ${cycle.failures.length} could not be queued` : ''
      }. Repeating this action reuses this week's runs.`);
      setTab('campaigns');
      await loadRuns();
      await loadAll();
    } catch (error) {
      setCycleMessage(String(error));
    } finally {
      setBusy(null);
    }
  }

  async function runWorkflow(workflowName: GrowthTrack) {
    const track = TRACKS[workflowName];
    setBusy(workflowName);
    setTab(track.tab);
    setActionMessage({ text: `${track.label} in progress…` });
    try {
      const run = await apiFetch<WorkflowRunItem>(`clients/${id}/workflows/start`, {
        method: 'POST',
        body: JSON.stringify({
          workflow_name: workflowName,
          campaign_id: (campaigns.find((campaign) => campaign.status === 'active') ?? campaigns[0])?.id ?? null,
          brief: brief || null,
          run_inline: true,
        }),
      });
      if (run.error || !['completed', 'waiting_approval'].includes(run.status)) {
        throw new Error(run.error ?? runLabel(run.status));
      }
      setBrief('');
      const count = Number(run.state_summary?.scored_leads_count ?? 0);
      const text = workflowName === 'lead_generation'
        ? count > 0 ? `${count} new prospects scored. Results are below.` : 'No new prospects found. Existing leads are below.'
        : run.status === 'waiting_approval' ? `${track.label} is ready for review.` : `${track.label} is ready. See Content below.`;
      setActionMessage({ text });
      await Promise.all([loadAll(), loadRuns()]);
    } catch (e) {
      setActionMessage({ text: `${track.label}: ${e instanceof Error ? e.message : String(e)}`, error: true });
    } finally {
      setBusy(null);
    }
  }

  async function handleProposal(proposalId: string, action: 'confirm' | 'reject') {
    setBusy(proposalId);
    try {
      await apiFetch(`clients/${id}/brand-proposals/${proposalId}/${action}`, { method: 'POST' });
      await loadAll();
    } catch (e) {
      alert(String(e));
    } finally {
      setBusy(null);
    }
  }

  async function handleReplan(campaignId: string) {
    const instr = window.prompt('Campaign replan instruction (applies to this campaign only):', 'Focus more on educational buyer checklists this month.');
    if (!instr) return;
    setBusy(campaignId);
    setActionMessage(null);
    try {
      await apiFetch(`clients/${id}/campaigns/${campaignId}/replan`, {
        method: 'POST',
        body: JSON.stringify({ instruction: instr }),
      });
      await loadAll();
      setActionMessage({ text: 'Strategist updated this campaign plan and upcoming content slots below.' });
    } catch (e) {
      setActionMessage({ text: `Strategist Replan failed: ${e instanceof Error ? e.message : String(e)}`, error: true });
    } finally {
      setBusy(null);
    }
  }

  async function handleSimulateReply(leadId: string) {
    if (replyBody.trim().length < 3) {
      setActionMessage({ text: 'Type at least 3 characters (or pick a sample reply below) before clicking Classify Reply.', error: true });
      return;
    }
    setBusy('reply');
    setActionMessage(null);
    try {
      const res = await apiFetch<{ classification: string; lead_status: string; suggested_next_action: string }>(
        `clients/${id}/leads/${leadId}/replies`,
        { method: 'POST', body: JSON.stringify({ body: replyBody.trim() }) },
      );
      setReplyResult(`Classified as ${res.classification.toUpperCase()} -> lead is now ${res.lead_status}. ${res.suggested_next_action}`);
      setReplyTarget(null);
      setReplyBody('');
      await loadAll();
    } catch (e) {
      setActionMessage({ text: `Classify Reply failed: ${e instanceof Error ? e.message : String(e)}`, error: true });
    } finally {
      setBusy(null);
    }
  }

  async function openDigest() {
    try {
      const data = await apiFetch<{ url: string }>(`clients/${id}/digests/generate`, { method: 'POST' });
      window.open(`/api/proxy/${data.url.replace('/api/v1/', '')}`, '_blank', 'noopener,noreferrer');
    } catch (error) {
      alert(String(error));
    }
  }

  function startEditBrand() {
    setBrandForm({
      logo_url: kit?.logo_url || '',
      primary_color: kit?.primary_color || '#0f172a',
      accent_color: kit?.accent_color || '#38bdf8',
      tagline: kit?.tagline || '',
      founder_name: kit?.founder_name || '',
      founder_title: kit?.founder_title || '',
      tone: activeProfile?.tone || '',
      positioning: activeProfile?.positioning || '',
      voice_rules_text: (activeProfile?.voice_rules || []).join('\n'),
      proof_points_text: (activeProfile?.proof_points || []).join('\n'),
      banned_words_text: (activeProfile?.banned_words || []).join(', '),
      pillars_text: (activeProfile?.content_pillars || []).join(', '),
      change_reason: 'Operator updated Brand Brain',
    });
    setEditingBrand(true);
  }

  async function saveBrandChanges(e: React.FormEvent) {
    e.preventDefault();
    setBusy('brand-edit');
    setActionMessage(null);
    try {
      await apiFetch(`clients/${id}/brand-kit`, {
        method: 'PUT',
        body: JSON.stringify({
          logo_url: brandForm.logo_url.trim() || null,
          primary_color: brandForm.primary_color,
          accent_color: brandForm.accent_color,
          tagline: brandForm.tagline.trim() || null,
          founder_name: brandForm.founder_name.trim() || null,
          founder_title: brandForm.founder_title.trim() || null,
        }),
      });
      const updatedProfile = await apiFetch<BrandProfile>(`clients/${id}/brand-profile`, {
        method: 'PUT',
        body: JSON.stringify({
          tone: brandForm.tone.trim() || undefined,
          positioning: brandForm.positioning.trim() || undefined,
          voice_rules: brandForm.voice_rules_text.split('\n').map((s) => s.trim()).filter(Boolean),
          proof_points: brandForm.proof_points_text.split('\n').map((s) => s.trim()).filter(Boolean),
          banned_words: brandForm.banned_words_text.split(',').map((s) => s.trim()).filter(Boolean),
          content_pillars: brandForm.pillars_text.split(',').map((s) => s.trim()).filter(Boolean),
          change_reason: brandForm.change_reason.trim() || 'Operator updated Brand Brain',
        }),
      });
      setEditingBrand(false);
      await loadAll();
      setActionMessage({ text: `Saved Brand Kit and created Brand Profile v${updatedProfile.version}.` });
    } catch (err) {
      setActionMessage({ text: `Failed to save brand settings: ${err instanceof Error ? err.message : String(err)}`, error: true });
    } finally {
      setBusy(null);
    }
  }

  async function changePolicy(policy: ClientSummary['autonomy_policy']) {
    setBusy('policy');
    try {
      const updated = await apiFetch<Pick<ClientSummary, 'autonomy_policy'>>(`clients/${id}/policy`, {
        method: 'PATCH', body: JSON.stringify({ autonomy_policy: policy }),
      });
      setClient((previous) => previous && { ...previous, autonomy_policy: updated.autonomy_policy });
    } catch (error) {
      alert(String(error));
    } finally {
      setBusy(null);
    }
  }

  const activeProfile = profiles.find((p) => p.is_active) || profiles[0];
  const pendingProps = proposals.filter((p) => p.status === 'pending');
  const activeCampaign = campaigns.find((campaign) => campaign.status === 'active');
  const cycleRuns = activeCampaign ? runs.filter((run) => run.campaign_id === activeCampaign.id && run.idempotency_key.startsWith('growth:')) : [];
  const latestWeek = cycleRuns[0]?.idempotency_key.split(':')[1];
  const latestCycle = cycleRuns.filter((run) => run.idempotency_key.split(':')[1] === latestWeek);

  return (
    <AppShell>
      {loadError && <p role="alert" className="mb-4 text-sm text-red-800">{loadError}</p>}
      <div className="mb-4">
        <Link href="/" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900">
          <ArrowLeft className="w-4 h-4" /> All clients
        </Link>
      </div>

      {/* Brand Brain Header */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm mb-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-center gap-4">
            {client && (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={logoProxyUrl(kit?.logo_url || client.logo_url, client.slug)}
                alt={client.name}
                className="w-14 h-14 rounded-xl border border-slate-200"
              />
            )}
            <div>
              <h1 className="text-xl font-bold text-slate-900">{client?.name || 'Client workspace'}</h1>
              <p className="text-sm text-slate-600 mt-0.5">{kit?.tagline || activeProfile?.positioning}</p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button onClick={queueCycle} disabled={Boolean(busy) || !activeProfile}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-700 text-white text-sm font-medium hover:bg-emerald-800 disabled:opacity-50">
              <Play className="w-4 h-4" /> Queue weekly cycle
            </button>
            <button
              onClick={openDigest}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 text-sm font-medium hover:bg-slate-50"
            >
              Open digest <ExternalLink className="w-4 h-4" />
            </button>
          </div>
        </div>
        {cycleMessage && <p role="status" className="mt-3 text-sm text-slate-600">
          {cycleMessage} <Link href="/runs" className="underline">View workflow runs</Link>
        </p>}

        {client && <details className="group mt-4 border-t border-slate-100 pt-3">
          <summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-medium text-slate-700 [&::-webkit-details-marker]:hidden">
            <ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden="true" /> Brand and approval settings
          </summary>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <label className="flex flex-wrap items-center gap-2 text-sm">
              Approval policy
              <select value={client.autonomy_policy} disabled={Boolean(busy)} onChange={(event) => changePolicy(event.target.value as ClientSummary['autonomy_policy'])}
                className="rounded-md border border-slate-300 bg-white px-2 py-1">
                <option value="review_by_exception">Review flagged drafts</option>
                <option value="full_review">Review every draft</option>
                <option value="autopilot">Autopilot</option>
              </select>
            </label>
            <button
              type="button"
              onClick={() => (editingBrand ? setEditingBrand(false) : startEditBrand())}
              className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-medium hover:bg-slate-50"
            >
              {editingBrand ? 'Cancel edit' : 'Edit Brand Kit & Profile'}
            </button>
          </div>
          {editingBrand ? (
            <form onSubmit={saveBrandChanges} className="mt-4 space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs">
              <div className="grid sm:grid-cols-3 gap-3">
                <div>
                  <label className="block font-medium text-slate-600 mb-1">Logo URL</label>
                  <input value={brandForm.logo_url} onChange={(e) => setBrandForm({ ...brandForm, logo_url: e.target.value })}
                    className="w-full border border-slate-300 bg-white rounded-md px-2.5 py-1.5" />
                </div>
                <div>
                  <label className="block font-medium text-slate-600 mb-1">Founder Name</label>
                  <input value={brandForm.founder_name} onChange={(e) => setBrandForm({ ...brandForm, founder_name: e.target.value })}
                    className="w-full border border-slate-300 bg-white rounded-md px-2.5 py-1.5" />
                </div>
                <div>
                  <label className="block font-medium text-slate-600 mb-1">Founder Title</label>
                  <input value={brandForm.founder_title} onChange={(e) => setBrandForm({ ...brandForm, founder_title: e.target.value })}
                    className="w-full border border-slate-300 bg-white rounded-md px-2.5 py-1.5" />
                </div>
              </div>
              <div className="grid sm:grid-cols-4 gap-3">
                <div>
                  <label className="block font-medium text-slate-600 mb-1">Primary Color</label>
                  <input type="color" value={brandForm.primary_color} onChange={(e) => setBrandForm({ ...brandForm, primary_color: e.target.value })}
                    className="h-8 w-full border border-slate-300 bg-white rounded-md px-1" />
                </div>
                <div>
                  <label className="block font-medium text-slate-600 mb-1">Accent Color</label>
                  <input type="color" value={brandForm.accent_color} onChange={(e) => setBrandForm({ ...brandForm, accent_color: e.target.value })}
                    className="h-8 w-full border border-slate-300 bg-white rounded-md px-1" />
                </div>
                <div className="sm:col-span-2">
                  <label className="block font-medium text-slate-600 mb-1">Tagline</label>
                  <input value={brandForm.tagline} onChange={(e) => setBrandForm({ ...brandForm, tagline: e.target.value })}
                    className="w-full border border-slate-300 bg-white rounded-md px-2.5 py-1.5" />
                </div>
              </div>
              <div className="grid sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-slate-600 mb-1">Tone</label>
                  <input value={brandForm.tone} onChange={(e) => setBrandForm({ ...brandForm, tone: e.target.value })}
                    className="w-full border border-slate-300 bg-white rounded-md px-2.5 py-1.5" />
                </div>
                <div>
                  <label className="block font-medium text-slate-600 mb-1">Positioning</label>
                  <input value={brandForm.positioning} onChange={(e) => setBrandForm({ ...brandForm, positioning: e.target.value })}
                    className="w-full border border-slate-300 bg-white rounded-md px-2.5 py-1.5" />
                </div>
              </div>
              <div className="grid sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-slate-600 mb-1">Voice Rules (one per line)</label>
                  <textarea rows={3} value={brandForm.voice_rules_text} onChange={(e) => setBrandForm({ ...brandForm, voice_rules_text: e.target.value })}
                    className="w-full border border-slate-300 bg-white rounded-md px-2.5 py-1.5" />
                </div>
                <div>
                  <label className="block font-medium text-slate-600 mb-1">Verified Proof Points (one per line)</label>
                  <textarea rows={3} value={brandForm.proof_points_text} onChange={(e) => setBrandForm({ ...brandForm, proof_points_text: e.target.value })}
                    className="w-full border border-slate-300 bg-white rounded-md px-2.5 py-1.5" />
                </div>
              </div>
              <div className="grid sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-slate-600 mb-1">Banned Words (comma-separated)</label>
                  <input value={brandForm.banned_words_text} onChange={(e) => setBrandForm({ ...brandForm, banned_words_text: e.target.value })}
                    className="w-full border border-slate-300 bg-white rounded-md px-2.5 py-1.5" />
                </div>
                <div>
                  <label className="block font-medium text-slate-600 mb-1">Content Pillars (comma-separated)</label>
                  <input value={brandForm.pillars_text} onChange={(e) => setBrandForm({ ...brandForm, pillars_text: e.target.value })}
                    className="w-full border border-slate-300 bg-white rounded-md px-2.5 py-1.5" />
                </div>
              </div>
              <div className="flex items-center justify-end gap-2 pt-1">
                <button type="button" onClick={() => setEditingBrand(false)}
                  className="px-3 py-1.5 rounded-md border border-slate-300 bg-white text-slate-700">
                  Cancel
                </button>
                <button type="submit" disabled={busy === 'brand-edit'}
                  className="px-4 py-1.5 rounded-md bg-slate-900 text-white font-semibold disabled:opacity-50">
                  {busy === 'brand-edit' ? 'Saving…' : `Save & Create Profile v${(activeProfile?.version || 1) + 1}`}
                </button>
              </div>
            </form>
          ) : (
            <>
              {activeProfile && <p className="mt-3 text-sm text-slate-600">Brand profile v{activeProfile.version} · {activeProfile.tone}</p>}
              {activeProfile && <div className="grid md:grid-cols-3 gap-4 mt-3 text-xs">
                <div>
                  <div className="font-semibold text-slate-700 mb-1">Voice Rules</div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-600">
                    {activeProfile.voice_rules.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <div className="font-semibold text-slate-700 mb-1">Verified Proof Points</div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-600">
                    {activeProfile.proof_points.map((p, i) => (
                      <li key={i}>{p}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <div className="font-semibold text-slate-700 mb-1">Banned Words &amp; Pillars</div>
                  <div className="text-red-700 mb-1">Banned: {activeProfile.banned_words.join(', ') || 'None'}</div>
                  <div className="text-slate-600">Pillars: {activeProfile.content_pillars.join(' · ')}</div>
                </div>
              </div>}
            </>
          )}
        </details>}

        {pendingProps.length > 0 && (
          <div className="mt-4 p-3 rounded-lg bg-amber-50 border border-amber-200">
            <div className="text-xs font-semibold text-amber-900 mb-2">
              Brand rules awaiting approval
            </div>
            {pendingProps.map((p) => (
              <div key={p.id} className="flex flex-wrap items-center justify-between gap-3 py-1 text-sm">
                <span>
                  <strong className="text-xs uppercase text-amber-700">[{p.category}]</strong> {p.rule_text}
                </span>
                <div className="flex gap-2">
                  <button
                    disabled={busy === p.id}
                    onClick={() => handleProposal(p.id, 'confirm')}
                    className="px-2.5 py-1 rounded bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700"
                  >
                    Approve rule
                  </button>
                  <button
                    disabled={busy === p.id}
                    onClick={() => handleProposal(p.id, 'reject')}
                    className="px-2.5 py-1 rounded border border-slate-300 bg-white text-xs"
                  >
                    Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Action Runner Bar */}
      <details className="group mb-6 rounded-xl border border-slate-200 bg-white p-4">
        <summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-medium text-slate-700 [&::-webkit-details-marker]:hidden">
          <ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden="true" /> Manual workflow controls
        </summary>
        <div className="mt-3 flex flex-wrap items-center gap-3">
        <input
          value={brief}
          onChange={(e) => setBrief(e.target.value)}
          placeholder="Optional post brief"
          aria-label="Post brief"
          className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
        />
        <button
          disabled={!!busy}
          onClick={() => runWorkflow('content')}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-900 text-white text-sm font-medium hover:bg-slate-800 disabled:opacity-50"
        >
          <Play className="w-4 h-4" /> {busy === 'content' ? 'Running…' : 'Draft content'}
        </button>
        <button
          disabled={!!busy}
          onClick={() => runWorkflow('personal_brand')}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium hover:bg-slate-50 disabled:opacity-50"
        >
          <Sparkles className="w-4 h-4" /> {busy === 'personal_brand' ? 'Running…' : 'Draft founder post'}
        </button>
        <button
          disabled={!!busy}
          onClick={() => runWorkflow('lead_generation')}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-sky-600 text-white text-sm font-medium hover:bg-sky-700 disabled:opacity-50"
        >
          <UserPlus className="w-4 h-4" /> {busy === 'lead_generation' ? 'Running…' : 'Find leads'}
        </button>
        </div>
      </details>

      {/* Tabs */}
      <div className="flex flex-wrap gap-1 border-b border-slate-200 mb-4 text-sm">
        {(['campaigns', 'assets', 'leads', 'insights'] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            aria-pressed={tab === t}
            className={`px-2 py-2 sm:px-4 font-medium border-b-2 -mb-px capitalize ${
              tab === t ? 'border-slate-900 text-slate-900' : 'border-transparent text-slate-500 hover:text-slate-700'
            }`}
          >
            {t === 'assets' ? 'Content' : t}
          </button>
        ))}
      </div>

      {actionMessage && <p role={actionMessage.error ? 'alert' : 'status'}
        className={`mb-4 rounded-lg border px-4 py-3 text-sm ${actionMessage.error ? 'border-red-200 bg-red-50 text-red-900' : 'border-emerald-200 bg-emerald-50 text-emerald-900'}`}>
        {actionMessage.text}
      </p>}

      {tab === 'campaigns' && (
        <div className="space-y-4">
          {activeCampaign && <section aria-label="Campaign workflow status" className="rounded-xl border border-slate-200 bg-white p-4">
            <h2 className="font-semibold text-slate-900">Active campaign: {activeCampaign.name}</h2>
            <ul className="mt-3 grid gap-2 sm:grid-cols-3">
              {Object.entries(TRACKS).map(([workflow, track]) => {
                const run = latestCycle.find((item) => item.workflow_name === workflow);
                return <li key={workflow} className="rounded-lg bg-slate-50 px-3 py-2 text-sm">
                  <span className="block font-medium text-slate-900">{track.label}</span>
                  <span className="text-slate-600">{run ? runLabel(run.status) : 'Not queued'}</span>
                  {run?.error && <p className="text-xs text-red-800">{run.error}</p>}
                  {run?.status === 'waiting_approval' && <Link href={`/queue?client_id=${id}`} className="ml-2 text-sm text-emerald-800 underline">Review</Link>}
                  {run?.status === 'completed' && <button onClick={() => setTab(track.tab)} className="ml-2 text-sm text-emerald-800 underline">View results</button>}
                </li>;
              })}
            </ul>
          </section>}
          {campaigns.map((camp) => {
            const sc = scorecards[camp.id];
            return (
              <div key={camp.id} className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="font-bold text-slate-900">{camp.name}</h3>
                      {sc && (
                        <span
                          className={`px-2.5 py-0.5 rounded-full text-xs font-semibold uppercase ${
                            sc.verdict === 'exceeding'
                              ? 'bg-emerald-100 text-emerald-800'
                              : sc.verdict === 'on_track'
                                ? 'bg-sky-100 text-sky-800'
                                : sc.verdict === 'underperforming'
                                  ? 'bg-red-100 text-red-800'
                                  : 'bg-slate-100 text-slate-700'
                          }`}
                        >
                          {sc.verdict}
                        </span>
                      )}
                    </div>
                    <p className="text-sm text-slate-600 mt-1">{camp.goal}</p>
                    {sc && (
                      <p className="text-xs text-slate-500 mt-1">
                        {sc.summary} · Voice drift (avg edit distance): <strong>{sc.voice_drift_avg_edit_distance}</strong>
                      </p>
                    )}
                  </div>
                  <button
                    disabled={busy === camp.id}
                    onClick={() => handleReplan(camp.id)}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-medium hover:bg-slate-50 disabled:opacity-50"
                  >
                    {busy === camp.id ? 'Replanning...' : 'Strategist Replan'}
                  </button>
                </div>

                {sc && sc.kpis.length > 0 && (
                  <div className="grid sm:grid-cols-3 gap-3 mt-4">
                    {sc.kpis.map((k) => (
                      <div key={k.metric} className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs">
                        <div className="flex justify-between font-medium text-slate-700">
                          <span className="capitalize">{k.metric.replace(/_/g, ' ')}</span>
                          <span className="uppercase text-slate-400">{k.category}</span>
                        </div>
                        <div className="text-lg font-bold text-slate-900 mt-1">
                          {k.actual} <span className="text-xs font-normal text-slate-500">/ {k.target} target</span>
                        </div>
                        <div className="text-slate-500">Pace vs prorated: {k.attainment_pct}%</div>
                      </div>
                    ))}
                  </div>
                )}

                {(() => {
                  const plan = (camp.plan || {}) as {
                    objective?: string;
                    content_pillars?: string[];
                    content_slots?: Array<{
                      slot_key?: string;
                      channel?: string;
                      pillar?: string;
                      topic?: string;
                      hook_angle?: string;
                    }>;
                  };
                  const slots = Array.isArray(plan.content_slots) ? plan.content_slots : [];
                  const pillars = Array.isArray(plan.content_pillars) ? plan.content_pillars : [];
                  if (!slots.length && !pillars.length) return null;
                  return (
                    <div className="mt-4 pt-4 border-t border-slate-100 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="font-semibold text-slate-700 uppercase">Strategist Campaign Plan</span>
                        {pillars.length > 0 && (
                          <span className="text-slate-500">Pillars: {pillars.join(' · ')}</span>
                        )}
                      </div>
                      {plan.objective && (
                        <p className="text-xs text-slate-600">{plan.objective}</p>
                      )}
                      {slots.length > 0 && (
                        <div className="grid sm:grid-cols-2 gap-2">
                          {slots.map((slot, idx) => (
                            <div key={slot.slot_key || idx} className="p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs">
                              <div className="flex flex-wrap items-center justify-between gap-2 text-slate-500">
                                <span className="uppercase">{slot.channel || 'linkedin'} · {slot.pillar || 'Core'}</span>
                                {slot.hook_angle && <span className="text-slate-600">Hook: {slot.hook_angle}</span>}
                              </div>
                              <div className="font-medium text-slate-900 mt-0.5">{slot.topic}</div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })()}
              </div>
            );
          })}
        </div>
      )}

      {tab === 'assets' && (
        <div className="bg-white border border-slate-200 rounded-xl divide-y divide-slate-100">
          {assets.map((a) => (
            <div key={a.id} className="p-4 flex items-start justify-between gap-4">
              <div>
                <div className="flex items-center gap-2 text-xs text-slate-500">
                  <span className="uppercase font-semibold">{a.service}</span>
                  <span>•</span>
                  <span>{a.channel}</span>
                  <span>•</span>
                  <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-800 font-medium">{a.status}</span>
                  {a.latest_version && <span>v{a.latest_version.version}</span>}
                </div>
                <div className="font-semibold text-slate-900 mt-1">{a.title}</div>
                <p className="text-sm text-slate-600 mt-1 line-clamp-2">{a.latest_version?.body}</p>
              </div>
              {a.status === 'in_review' && (
                <Link
                  href={`/queue?client_id=${id}`}
                  className="px-3 py-1.5 rounded-lg bg-amber-500 text-white text-xs font-medium shrink-0"
                >
                  Review in Queue
                </Link>
              )}
            </div>
          ))}
        </div>
      )}

      {tab === 'leads' && (
        <div className="space-y-3">
          {replyResult && (
            <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-900 text-sm">{replyResult}</div>
          )}
          <div className="bg-white border border-slate-200 rounded-xl divide-y divide-slate-100">
            {leads.map((l) => (
              <div key={l.id} className="p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="font-semibold text-slate-900">
                      {l.full_name} <span className="font-normal text-slate-500">— {l.title} at {l.company}</span>
                    </div>
                    <div className="text-xs text-slate-500 mt-0.5">
                      {l.email || 'No verified email'} · Confidence: {(l.enrichment_confidence * 100).toFixed(0)}% · Breakdown:{' '}
                      {Object.entries(l.score_breakdown || {})
                        .map(([k, v]) => `${k}:${v}`)
                        .join(', ')}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="px-2.5 py-1 rounded-full text-xs font-bold bg-slate-100">Score {l.score}/100</span>
                    <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-sky-100 text-sky-800">{l.status}</span>
                    {l.status !== 'disqualified' && (
                      <button
                        onClick={() => setReplyTarget(replyTarget === l.id ? null : l.id)}
                        className="px-2.5 py-1 rounded border border-slate-300 text-xs font-medium hover:bg-slate-50"
                      >
                        Simulate Reply
                      </button>
                    )}
                  </div>
                </div>
                {replyTarget === l.id && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      handleSimulateReply(l.id);
                    }}
                    className="mt-3 space-y-2"
                  >
                    <div className="flex gap-2">
                      <input
                        value={replyBody}
                        onChange={(e) => setReplyBody(e.target.value)}
                        placeholder="e.g. 'Looks expensive — how do you prevent compliance issues?' or 'Interested, book Tuesday!'"
                        className="flex-1 border border-slate-300 rounded-lg px-3 py-1.5 text-sm"
                      />
                      <button
                        type="submit"
                        disabled={busy === 'reply'}
                        className="px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-medium disabled:opacity-50"
                      >
                        {busy === 'reply' ? 'Classifying…' : 'Classify Reply'}
                      </button>
                    </div>
                    <div className="flex flex-wrap gap-1.5 text-xs">
                      <span className="text-slate-400">Quick fill:</span>
                      <button
                        type="button"
                        onClick={() => setReplyBody("Interested — let's book a 15-minute intro Tuesday!")}
                        className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 hover:bg-emerald-100"
                      >
                        Positive (Hot lead)
                      </button>
                      <button
                        type="button"
                        onClick={() => setReplyBody('Looks expensive — how do you handle SOC2 compliance and ROI?')}
                        className="px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 hover:bg-amber-100"
                      >
                        Objection (Creates Insight)
                      </button>
                      <button
                        type="button"
                        onClick={() => setReplyBody('Please unsubscribe and remove me from future emails.')}
                        className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200 hover:bg-slate-200"
                      >
                        Unsubscribe
                      </button>
                    </div>
                  </form>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'insights' && (
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-slate-900">Active Learning Insights (Cross-Feed &amp; Performance)</h3>
            <span className="text-xs text-slate-500">Profile versions: {profiles.map((p) => `v${p.version}`).join(', ')}</span>
          </div>
          {insights.map((ins) => (
            <div key={ins.id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-sm">
              <span className="px-2 py-0.5 rounded bg-slate-200 text-slate-800 text-xs font-semibold uppercase mr-2">
                {ins.kind}
              </span>
              {ins.statement}
            </div>
          ))}
        </div>
      )}
    </AppShell>
  );
}
