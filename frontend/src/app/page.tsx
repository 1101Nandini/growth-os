'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { ArrowRight, Plus, Search } from 'lucide-react';
import { AppShell } from '@/components/AppShell';
import { apiFetch, logoProxyUrl } from '@/lib/api';
import type { ClientSummary } from '@/lib/types';

export default function OperatorDashboardPage() {
  const router = useRouter();
  const [clients, setClients] = useState<ClientSummary[]>([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [showOnboard, setShowOnboard] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [createdClientId, setCreatedClientId] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: '',
    industry: '',
    autonomy_policy: 'review_by_exception',
    monthly_budget_usd: '100',
    website_url: '',
    founder_name: '',
    founder_title: 'Founder & CEO',
    founder_profile_text: '',
    target_audience: '',
    services_offered: '',
    campaign_goal: '',
    tagline: '',
    logo_url: '',
    primary_color: '#0f172a',
    accent_color: '#38bdf8',
    proof_points_text: '',
    banned_words_text: '',
    call_transcript: '',
  });

  async function loadData() {
    setLoading(true);
    setError(null);
    try {
      setClients(await apiFetch<ClientSummary[]>('clients'));
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadData();
  }, []);

  async function handleOnboardSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      const slug =
        form.name
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, '-')
          .replace(/^-|-$/g, '');
      const id = createdClientId ?? (await apiFetch<{ id: string }>('clients', {
        method: 'POST',
        body: JSON.stringify({
          name: form.name,
          slug,
          industry: form.industry || null,
          autonomy_policy: form.autonomy_policy,
          monthly_budget_usd: Number(form.monthly_budget_usd) || 100,
        }),
      })).id;
      setCreatedClientId(id);
      const proofPoints = form.proof_points_text
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean);
      const bannedWords = form.banned_words_text
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      const run = await apiFetch<{ status: string; error: string | null }>(`clients/${id}/onboard`, {
        method: 'POST',
        body: JSON.stringify({
          website_url: form.website_url || null,
          founder_name: form.founder_name || null,
          founder_title: form.founder_title || null,
          founder_profile_text: form.founder_profile_text || null,
          call_transcript: form.call_transcript || null,
          target_audience: form.target_audience || null,
          services_offered: form.services_offered || null,
          campaign_goal: form.campaign_goal || null,
          tagline: form.tagline || null,
          logo_url: form.logo_url || null,
          primary_color: form.primary_color || '#0f172a',
          accent_color: form.accent_color || '#38bdf8',
          proof_points: proofPoints,
          banned_words: bannedWords,
        }),
      });
      if (run.status !== 'completed') throw new Error(run.error || `Onboarding ended in ${run.status}`);
      setShowOnboard(false);
      router.push(`/clients/${id}`);
    } catch (err) {
      alert(String(err));
    } finally {
      setSubmitting(false);
    }
  }

  const query = search.trim().toLowerCase();
  const visibleClients = clients.filter((client) => `${client.name} ${client.industry ?? ''}`.toLowerCase().includes(query));

  return (
    <AppShell>
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-bold tracking-tight text-slate-950 sm:text-3xl">Clients</h1>
        <button type="button" onClick={() => { setCreatedClientId(null); setShowOnboard(true); }}
          className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800">
          <Plus className="size-4" aria-hidden="true" /> Add client
        </button>
      </header>

      <section aria-label="Client workspaces" className="overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="border-b border-slate-200 p-4">
          <label className="flex max-w-sm items-center gap-2 rounded-lg border border-slate-300 px-3 focus-within:border-emerald-700">
            <Search className="size-4 shrink-0 text-slate-500" aria-hidden="true" />
            <span className="sr-only">Search clients</span>
            <input type="search" value={search} onChange={(event) => setSearch(event.target.value)}
              placeholder="Search clients" className="min-w-0 flex-1 bg-transparent py-2 text-sm outline-none" />
          </label>
        </div>
        {loading && <p role="status" className="p-5 text-sm text-slate-600">Loading clients…</p>}
        {error && <div role="alert" className="flex flex-wrap items-center gap-3 p-5 text-sm text-red-800">
          <span>{error}</span>
          <button onClick={loadData} className="font-semibold underline">Retry</button>
        </div>}
        {!loading && !error && (visibleClients.length ? <ClientList clients={visibleClients} /> : (
          <p className="p-5 text-sm text-slate-600">{query ? 'No matching client workspaces.' : 'No client workspaces yet.'}</p>
        ))}
      </section>

      {showOnboard && (
        <div className="fixed inset-0 bg-slate-950/50 flex items-center justify-center p-4 z-50">
          <div role="dialog" aria-modal="true" aria-labelledby="add-client-title"
            onKeyDown={(event) => { if (event.key === 'Escape' && !submitting) setShowOnboard(false); }}
            className="bg-white rounded-xl max-w-lg w-full max-h-full overflow-y-auto p-6 shadow-xl border border-slate-200">
            <h2 id="add-client-title" className="text-lg font-bold mb-1">Add client</h2>
            <p className="text-xs text-slate-500 mb-4">Create a brand profile and the first campaign from your client brief.</p>
            <form onSubmit={handleOnboardSubmit} className="space-y-3 text-sm">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="onboard-name" className="block text-xs font-medium text-slate-600 mb-1">Company Name *</label>
                  <input
                    id="onboard-name"
                    name="name"
                    required
                    autoFocus
                    disabled={Boolean(createdClientId)}
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="Acme FinOps"
                    className="w-full border border-slate-300 rounded-lg px-3 py-1.5"
                  />
                </div>
                <div>
                  <label htmlFor="onboard-industry" className="block text-xs font-medium text-slate-600 mb-1">Industry</label>
                  <input
                    id="onboard-industry"
                    name="industry"
                    disabled={Boolean(createdClientId)}
                    value={form.industry}
                    onChange={(e) => setForm({ ...form, industry: e.target.value })}
                    className="w-full border border-slate-300 rounded-lg px-3 py-1.5"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="onboard-website" className="block text-xs font-medium text-slate-600 mb-1">Website URL</label>
                  <input
                    id="onboard-website"
                    name="website_url"
                    value={form.website_url}
                    onChange={(e) => setForm({ ...form, website_url: e.target.value })}
                    placeholder="https://example.com"
                    className="w-full border border-slate-300 rounded-lg px-3 py-1.5"
                  />
                </div>
                <div>
                  <label htmlFor="onboard-policy" className="block text-xs font-medium text-slate-600 mb-1">Approval policy</label>
                  <select
                    id="onboard-policy"
                    name="autonomy_policy"
                    disabled={Boolean(createdClientId)}
                    value={form.autonomy_policy}
                    onChange={(e) => setForm({ ...form, autonomy_policy: e.target.value })}
                    className="w-full border border-slate-300 rounded-lg px-3 py-1.5"
                  >
                    <option value="full_review">Review every draft</option>
                    <option value="review_by_exception">Review flagged drafts</option>
                    <option value="autopilot">Autopilot</option>
                  </select>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="onboard-founder-name" className="block text-xs font-medium text-slate-600 mb-1">Founder name</label>
                  <input id="onboard-founder-name" name="founder_name" value={form.founder_name} onChange={(e) => setForm({ ...form, founder_name: e.target.value })}
                    placeholder="Arjun Mehta"
                    className="w-full border border-slate-300 rounded-lg px-3 py-1.5" />
                </div>
                <div>
                  <label htmlFor="onboard-founder-title" className="block text-xs font-medium text-slate-600 mb-1">Founder title</label>
                  <input id="onboard-founder-title" name="founder_title" value={form.founder_title} onChange={(e) => setForm({ ...form, founder_title: e.target.value })}
                    placeholder="Founder & CEO"
                    className="w-full border border-slate-300 rounded-lg px-3 py-1.5" />
                </div>
              </div>
              <div>
                <label htmlFor="onboard-founder-bio" className="block text-xs font-medium text-slate-600 mb-1">Founder bio and voice notes</label>
                <textarea
                  id="onboard-founder-bio"
                  name="founder_profile_text"
                  rows={2}
                  value={form.founder_profile_text}
                  onChange={(e) => setForm({ ...form, founder_profile_text: e.target.value })}
                  placeholder="Paste a bio, sample posts, or notes on the founder’s voice"
                  className="w-full border border-slate-300 rounded-lg px-3 py-1.5"
                />
              </div>
              <div>
                <label htmlFor="onboard-services" className="block text-xs font-medium text-slate-600 mb-1">Services offered</label>
                <input
                  id="onboard-services"
                  name="services_offered"
                  value={form.services_offered}
                  onChange={(e) => setForm({ ...form, services_offered: e.target.value })}
                  placeholder="Automated AP & treasury automation for mid-market CFOs"
                  className="w-full border border-slate-300 rounded-lg px-3 py-1.5"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="onboard-icp" className="block text-xs font-medium text-slate-600 mb-1">Target audience (ICP)</label>
                  <input id="onboard-icp" name="target_audience" value={form.target_audience} onChange={(e) => setForm({ ...form, target_audience: e.target.value })}
                    placeholder="Mid-market CFOs (50-500 staff)"
                    className="w-full border border-slate-300 rounded-lg px-3 py-1.5" />
                </div>
                <div>
                  <label htmlFor="onboard-goal" className="block text-xs font-medium text-slate-600 mb-1">30-day growth goal</label>
                  <input id="onboard-goal" name="campaign_goal" value={form.campaign_goal} onChange={(e) => setForm({ ...form, campaign_goal: e.target.value })}
                    placeholder="Book 10 qualified discovery calls"
                    className="w-full border border-slate-300 rounded-lg px-3 py-1.5" />
                </div>
              </div>

              <details className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                  Brand kit, logo, budget, proof points &amp; guardrails (optional)
                </summary>
                <div className="mt-3 space-y-3">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label htmlFor="onboard-logo" className="block text-xs font-medium text-slate-600 mb-1">Brand logo URL</label>
                      <input id="onboard-logo" name="logo_url" value={form.logo_url} onChange={(e) => setForm({ ...form, logo_url: e.target.value })}
                        placeholder="https://... (blank = auto SVG)"
                        className="w-full border border-slate-300 bg-white rounded-lg px-3 py-1.5" />
                    </div>
                    <div>
                      <label htmlFor="onboard-budget" className="block text-xs font-medium text-slate-600 mb-1">Monthly AI budget ($)</label>
                      <input id="onboard-budget" name="monthly_budget_usd" type="number" min="1" max="100000" step="1" disabled={Boolean(createdClientId)}
                        value={form.monthly_budget_usd}
                        onChange={(e) => setForm({ ...form, monthly_budget_usd: e.target.value })}
                        className="w-full border border-slate-300 bg-white rounded-lg px-3 py-1.5" />
                    </div>
                  </div>
                  <div className="grid grid-cols-3 gap-3">
                    <div className="col-span-1">
                      <label htmlFor="onboard-primary-color" className="block text-xs font-medium text-slate-600 mb-1">Primary color</label>
                      <input id="onboard-primary-color" name="primary_color" type="color" value={form.primary_color}
                        onChange={(e) => setForm({ ...form, primary_color: e.target.value })}
                        className="h-9 w-full border border-slate-300 bg-white rounded-lg px-1" />
                    </div>
                    <div className="col-span-1">
                      <label htmlFor="onboard-accent-color" className="block text-xs font-medium text-slate-600 mb-1">Accent color</label>
                      <input id="onboard-accent-color" name="accent_color" type="color" value={form.accent_color}
                        onChange={(e) => setForm({ ...form, accent_color: e.target.value })}
                        className="h-9 w-full border border-slate-300 bg-white rounded-lg px-1" />
                    </div>
                    <div className="col-span-1">
                      <label htmlFor="onboard-tagline" className="block text-xs font-medium text-slate-600 mb-1">Tagline</label>
                      <input id="onboard-tagline" name="tagline" value={form.tagline} onChange={(e) => setForm({ ...form, tagline: e.target.value })}
                        placeholder="Short brand line"
                        className="w-full border border-slate-300 bg-white rounded-lg px-2.5 py-1.5" />
                    </div>
                  </div>
                  <div>
                    <label htmlFor="onboard-proof-points" className="block text-xs font-medium text-slate-600 mb-1">
                      Verified proof points (one per line — trusted by Quality Gate)
                    </label>
                    <textarea id="onboard-proof-points" name="proof_points_text" rows={2} value={form.proof_points_text}
                      onChange={(e) => setForm({ ...form, proof_points_text: e.target.value })}
                      placeholder={"SOC2 Type II certified\nSupports 38 payout corridors\nAverage settlement under 4 hours"}
                      className="w-full border border-slate-300 bg-white rounded-lg px-3 py-1.5" />
                  </div>
                  <div>
                    <label htmlFor="onboard-banned-words" className="block text-xs font-medium text-slate-600 mb-1">
                      Banned words / off-limit phrases (comma-separated)
                    </label>
                    <input id="onboard-banned-words" name="banned_words_text" value={form.banned_words_text}
                      onChange={(e) => setForm({ ...form, banned_words_text: e.target.value })}
                      placeholder="synergy, guaranteed ROI, revolutionary"
                      className="w-full border border-slate-300 bg-white rounded-lg px-3 py-1.5" />
                  </div>
                  <div>
                    <label htmlFor="onboard-call-transcript" className="block text-xs font-medium text-slate-600 mb-1">
                      Onboarding call transcript / case study notes (indexed in pgvector)
                    </label>
                    <textarea id="onboard-call-transcript" name="call_transcript" rows={2} value={form.call_transcript}
                      onChange={(e) => setForm({ ...form, call_transcript: e.target.value })}
                      placeholder="Paste discovery call notes or customer case study..."
                      className="w-full border border-slate-300 bg-white rounded-lg px-3 py-1.5" />
                  </div>
                </div>
              </details>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => setShowOnboard(false)}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 text-slate-700"
                >
                  Cancel
                </button>
                <button
                  disabled={submitting}
                  type="submit"
                  className="px-4 py-1.5 rounded-lg bg-slate-900 text-white font-medium disabled:opacity-50"
                >
                {submitting ? 'Creating campaign and starting workflows…' : 'Create and onboard'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </AppShell>
  );
}

function ClientList({ clients }: { clients: ClientSummary[] }) {
  return (
    <ul className="divide-y divide-slate-100">
      {clients.map((client) => (
        <li key={client.id} className="flex items-center gap-3 px-4 py-3 hover:bg-slate-50">
          <Link href={`/clients/${client.id}`} className="group flex min-w-0 flex-1 items-center gap-3 rounded-md">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={logoProxyUrl(client.logo_url, client.slug)} alt="" className="size-9 shrink-0 rounded-lg" />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-semibold text-slate-900 group-hover:text-emerald-800">{client.name}</span>
              {client.industry && <span className="block truncate text-xs text-slate-500">{client.industry}</span>}
            </span>
            <ArrowRight className="size-4 shrink-0 text-slate-400 group-hover:text-emerald-700" aria-hidden="true" />
          </Link>
          {client.pending_approvals > 0 && <Link href={`/queue?client_id=${client.id}`}
            className="shrink-0 rounded-full bg-amber-50 px-2 py-1 text-xs font-medium text-amber-900 hover:bg-amber-100">
            {client.pending_approvals} to review
          </Link>}
        </li>
      ))}
    </ul>
  );
}
