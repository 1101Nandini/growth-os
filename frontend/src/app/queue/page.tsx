'use client';

import { Suspense, useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { AlertTriangle, Check, Edit3, RefreshCw, X } from 'lucide-react';
import { AppShell } from '@/components/AppShell';
import { apiFetch } from '@/lib/api';
import type { QueueItem } from '@/lib/types';

function QueueContent() {
  const searchParams = useSearchParams();
  const clientIdFilter = searchParams.get('client_id');

  const [items, setItems] = useState<QueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editBody, setEditBody] = useState('');
  const [regenId, setRegenId] = useState<string | null>(null);
  const [feedbackText, setFeedbackText] = useState('Too promotional. Make it more educational and avoid emojis.');
  const [revisionNotice, setRevisionNotice] = useState<{ text: string; error?: boolean; clientId?: string } | null>(null);

  const loadQueue = useCallback(async () => {
    setLoading(true);
    try {
      const q = clientIdFilter ? `queue?client_id=${clientIdFilter}` : 'queue';
      const data = await apiFetch<QueueItem[]>(q);
      setItems(data);
    } finally {
      setLoading(false);
    }
  }, [clientIdFilter]);

  useEffect(() => {
    loadQueue();
  }, [loadQueue]);

  async function handleApprove(item: QueueItem) {
    const hasCritical = Boolean(item.asset.latest_version?.deterministic_checks?.has_critical);
    let overrideReason: string | null = null;
    if (hasCritical) {
      overrideReason = window.prompt(
        'CRITICAL SAFETY FAILURE DETECTED. Enter an explicit audit override_reason to force approval (or Cancel and Regenerate):',
      );
      if (!overrideReason) return;
    }
    setBusyId(item.asset.id);
    setRevisionNotice(null);
    try {
      await apiFetch(`assets/${item.asset.id}/approve`, {
        method: 'POST',
        body: JSON.stringify({ selected_hook_index: 0, override_reason: overrideReason }),
      });
      setRevisionNotice({ text: `Approved "${item.asset.title}" and enqueued for delivery.` });
      await loadQueue();
    } catch (e) {
      setRevisionNotice({ text: e instanceof Error ? e.message : String(e), error: true });
    } finally {
      setBusyId(null);
    }
  }

  async function handleEditApprove(item: QueueItem) {
    setBusyId(item.asset.id);
    setRevisionNotice(null);
    try {
      await apiFetch(`assets/${item.asset.id}/edit-approve`, {
        method: 'POST',
        body: JSON.stringify({ body: editBody, notes: 'Operator refined draft' }),
      });
      setEditingId(null);
      setRevisionNotice({ text: `Saved edits and approved "${item.asset.title}" for delivery.` });
      await loadQueue();
    } catch (e) {
      setRevisionNotice({ text: e instanceof Error ? e.message : String(e), error: true });
    } finally {
      setBusyId(null);
    }
  }

  async function handleRegenerate(item: QueueItem) {
    if (!feedbackText.trim()) return;
    setBusyId(item.asset.id);
    setRevisionNotice({ text: 'Revising draft…' });
    try {
      const revision = await apiFetch<{ version: number | null; status: string; brand_rule_proposal_id: string | null }>(`assets/${item.asset.id}/regenerate`, {
        method: 'POST',
        body: JSON.stringify({ feedback: feedbackText }),
      });
      setRevisionNotice({
        text: `${revision.version ? `Draft v${revision.version}` : 'Revised draft'} ${revision.status === 'in_review' ? 'is ready for review.' : 'was saved.'}`,
        clientId: revision.brand_rule_proposal_id ? item.asset.client_id : undefined,
      });
      setRegenId(null);
      await loadQueue();
    } catch (e) {
      setRevisionNotice({ text: e instanceof Error ? e.message : String(e), error: true });
    } finally {
      setBusyId(null);
    }
  }

  async function handleReject(item: QueueItem) {
    const notes = window.prompt('Rejection reason:', 'Off-brand angle');
    if (!notes) return;
    setBusyId(item.asset.id);
    setRevisionNotice(null);
    try {
      await apiFetch(`assets/${item.asset.id}/reject`, {
        method: 'POST',
        body: JSON.stringify({ notes }),
      });
      setRevisionNotice({ text: `Rejected "${item.asset.title}".` });
      await loadQueue();
    } catch (e) {
      setRevisionNotice({ text: e instanceof Error ? e.message : String(e), error: true });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <AppShell>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-950 sm:text-3xl">Approvals</h1>
        </div>
        <button
          onClick={loadQueue}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium hover:bg-slate-50"
        >
          <RefreshCw className="w-4 h-4" /> Refresh
        </button>
      </div>

      {revisionNotice && <p role={revisionNotice.error ? 'alert' : 'status'}
        className={`mb-4 rounded-lg border p-3 text-sm ${revisionNotice.error ? 'border-red-200 bg-red-50 text-red-900' : 'border-emerald-200 bg-emerald-50 text-emerald-900'}`}>
        {revisionNotice.text}
        {revisionNotice.clientId && <> <a href={`/clients/${revisionNotice.clientId}`} className="underline">Review the proposed brand rule</a></>}
      </p>}

      {loading && <div className="text-sm text-slate-500">Loading review queue...</div>}
      {!loading && items.length === 0 && (
        <div className="bg-white border border-slate-200 rounded-xl p-8 text-center text-slate-500">
          No drafts awaiting review.
        </div>
      )}

      <div className="space-y-5">
        {items.map((item) => {
          const v = item.asset.latest_version;
          const det = v?.deterministic_checks;
          const q = v?.quality_scores;
          const hasCrit = Boolean(det?.has_critical) || q?.risk_level === 'critical';

          return (
            <div key={item.asset.id} className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-3 pb-3 border-b border-slate-100">
                <div>
                  <div className="flex items-center gap-2 text-xs">
                    <span className="font-bold text-slate-900">{item.client_name}</span>
                    <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700">{item.autonomy_policy}</span>
                    <span className="px-2 py-0.5 rounded bg-sky-100 text-sky-800">v{v?.version || 1}</span>
                    <span className="text-slate-500 uppercase">{item.asset.channel}</span>
                  </div>
                  <h2 className="text-lg font-bold text-slate-900 mt-1">{item.asset.title}</h2>
                </div>

                <div className="flex items-center gap-2 text-xs">
                  {q?.score !== undefined && (
                    <span className="px-2.5 py-1 rounded-lg bg-slate-100 font-semibold">
                      Score: {q.score}/100{q.factuality !== undefined && q.factuality !== null ? ` · Factuality: ${q.factuality}` : ''}
                    </span>
                  )}
                  <span
                    className={`px-2.5 py-1 rounded-lg font-semibold ${
                      hasCrit ? 'bg-red-100 text-red-800' : 'bg-amber-100 text-amber-800'
                    }`}
                  >
                    {hasCrit ? 'CRITICAL GATE BLOCK' : v?.gate_decision || 'human_review'}
                  </span>
                </div>
              </div>

              {(v?.gate_reasons?.length || 0) > 0 && (
                <div
                  className={`mt-3 p-3 rounded-lg border text-xs ${
                    hasCrit ? 'bg-red-50 border-red-200 text-red-900' : 'bg-amber-50 border-amber-200 text-amber-900'
                  }`}
                >
                  <div className="font-semibold flex items-center gap-1.5 mb-1">
                    <AlertTriangle className="w-4 h-4" /> Quality Gate Reasons:
                  </div>
                  <ul className="list-disc pl-5 space-y-0.5">
                    {v?.gate_reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>
              )}

              {v?.hook_variants && v.hook_variants.length > 0 && (
                <div className="mt-3 text-xs">
                  <span className="font-semibold text-slate-600">Hook Variants:</span>
                  <div className="mt-1 grid sm:grid-cols-2 gap-2">
                    {v.hook_variants.map((hk, idx) => (
                      <div key={idx} className="p-2 rounded bg-slate-50 border border-slate-200 text-slate-800">
                        <span className="font-semibold text-slate-500 mr-1">H{idx + 1}:</span>
                        {hk}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {editingId === item.asset.id ? (
                <div className="mt-3 space-y-2">
                  <textarea
                    rows={5}
                    value={editBody}
                    onChange={(e) => setEditBody(e.target.value)}
                    className="w-full border border-slate-300 rounded-lg p-3 text-sm"
                  />
                  <div className="flex gap-2">
                    <button
                      disabled={busyId === item.asset.id}
                      onClick={() => handleEditApprove(item)}
                      className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-medium"
                    >
                      Save Edit &amp; Approve (Logs Edit Distance)
                    </button>
                    <button
                      onClick={() => setEditingId(null)}
                      className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <div className="mt-3 grid gap-3 md:grid-cols-1">
                  <div className="p-3.5 rounded-lg bg-slate-50 border border-slate-200 whitespace-pre-wrap text-sm text-slate-800">
                    {v?.body}
                  </div>
                  {item.previous_version && (
                    <details className="text-xs text-slate-600">
                      <summary className="cursor-pointer font-medium text-sky-700">
                        Compare with previous version (v{item.previous_version.version})
                      </summary>
                      <div className="mt-2 p-3 rounded bg-slate-100 border border-slate-200 whitespace-pre-wrap">
                        {item.previous_version.body}
                      </div>
                    </details>
                  )}
                </div>
              )}

              {regenId === item.asset.id && (
                <div className="mt-3 p-3 rounded-lg bg-sky-50 border border-sky-200 space-y-2">
                  <div className="text-xs font-semibold text-sky-900">
                    Regenerate with Feedback (auto-parses asset vs campaign vs brand-rule proposals)
                  </div>
                  <input
                    value={feedbackText}
                    onChange={(e) => setFeedbackText(e.target.value)}
                    className="w-full border border-sky-300 rounded-lg px-3 py-1.5 text-sm bg-white"
                  />
                  <div className="flex gap-2">
                    <button
                      disabled={busyId === item.asset.id}
                      onClick={() => handleRegenerate(item)}
                      className="px-3 py-1.5 rounded-lg bg-sky-600 text-white text-xs font-medium disabled:opacity-50"
                    >
                      {busyId === item.asset.id ? 'Regenerating…' : `Run Feedback & Regenerate v${(v?.version || 1) + 1}`}
                    </button>
                    <button onClick={() => setRegenId(null)} className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs">
                      Cancel
                    </button>
                  </div>
                </div>
              )}

              <div className="mt-4 flex flex-wrap gap-2">
                <button
                  disabled={busyId === item.asset.id}
                  onClick={() => handleApprove(item)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700 disabled:opacity-50"
                >
                  <Check className="w-3.5 h-3.5" /> Approve &amp; Enqueue Outbox
                </button>
                <button
                  onClick={() => {
                    setEditingId(item.asset.id);
                    setEditBody(v?.body || '');
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-medium hover:bg-slate-50"
                >
                  <Edit3 className="w-3.5 h-3.5" /> Edit &amp; Approve
                </button>
                <button
                  onClick={() => setRegenId(regenId === item.asset.id ? null : item.asset.id)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg border border-sky-300 bg-sky-50 text-sky-800 text-xs font-medium hover:bg-sky-100"
                >
                  <RefreshCw className="w-3.5 h-3.5" /> Regenerate w/ Feedback
                </button>
                <button
                  disabled={busyId === item.asset.id}
                  onClick={() => handleReject(item)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg border border-red-200 text-red-700 text-xs font-medium hover:bg-red-50"
                >
                  <X className="w-3.5 h-3.5" /> Reject
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </AppShell>
  );
}

export default function ApprovalQueuePage() {
  return (
    <Suspense fallback={<div className="p-8 text-sm text-slate-500">Loading queue...</div>}>
      <QueueContent />
    </Suspense>
  );
}
