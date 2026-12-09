'use client';

import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, RotateCcw, Send } from 'lucide-react';
import { AppShell } from '@/components/AppShell';
import { apiFetch } from '@/lib/api';
import type { WorkflowRunItem } from '@/lib/types';

interface CostGroup {
  group: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  avg_latency_ms?: number;
}

interface OutboxRow {
  id: string;
  channel: string;
  status: string;
  attempts: number;
  external_id: string | null;
  adapter_mode: string;
  last_error: string | null;
}

export default function RunsObservabilityPage() {
  const [runs, setRuns] = useState<WorkflowRunItem[]>([]);
  const [selected, setSelected] = useState<WorkflowRunItem | null>(null);
  const [agentCosts, setAgentCosts] = useState<CostGroup[]>([]);
  const [outbox, setOutbox] = useState<OutboxRow[]>([]);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    const [r, c, o] = await Promise.all([
      apiFetch<WorkflowRunItem[]>('workflows/runs'),
      apiFetch<CostGroup[]>('observability/costs?group_by=agent'),
      apiFetch<OutboxRow[]>('observability/outbox'),
    ]);
    setRuns(r);
    setAgentCosts(c);
    setOutbox(o);
    setSelected((prev) => (prev ? r.find((x) => x.id === prev.id) || r[0] || null : r[0] || null));
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function triggerCron(job: string) {
    const res = await apiFetch<Record<string, unknown>>(`admin/cron/${job}`, { method: 'POST' });
    setStatusMsg(`${job}: ${JSON.stringify(res)}`);
    await loadAll();
  }

  async function recoverRun(runId: string) {
    await apiFetch(`workflows/runs/${runId}/recover`, { method: 'POST' });
    setStatusMsg(`Recovered run ${runId} from Postgres checkpoint.`);
    await loadAll();
  }

  return (
    <AppShell>
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-950 sm:text-3xl">Workflow runs</h1>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => triggerCron('publish_tick')}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 text-white text-xs font-medium"
          >
            <Send className="w-3.5 h-3.5" /> Process deliveries
          </button>
          <button
            onClick={() => triggerCron('reconcile_outbox')}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 bg-white text-xs font-medium"
          >
            Check uncertain deliveries
          </button>
          <button
            onClick={loadAll}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 bg-white text-xs font-medium"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>
      </div>

      {statusMsg && (
        <div className="mb-4 p-3 rounded-lg bg-sky-50 border border-sky-200 text-sky-900 text-xs">{statusMsg}</div>
      )}

      <div className="grid lg:grid-cols-12 gap-5 mb-6">
        <div className="lg:col-span-5 bg-white border border-slate-200 rounded-xl overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-slate-200 font-semibold text-sm">Recent Workflow Runs ({runs.length})</div>
          <div className="divide-y divide-slate-100 max-h-[460px] overflow-y-auto">
            {runs.map((r) => (
              <button
                key={r.id}
                onClick={() => setSelected(r)}
                className={`w-full text-left px-4 py-3 hover:bg-slate-50 flex items-center justify-between gap-2 ${
                  selected?.id === r.id ? 'bg-sky-50/70' : ''
                }`}
              >
                <div>
                  <div className="font-semibold text-sm text-slate-900">{r.workflow_name}</div>
                  <div className="text-xs text-slate-500 font-mono">{r.thread_id.slice(0, 12)}... · attempts: {r.attempts}</div>
                </div>
                <span
                  className={`px-2 py-0.5 rounded-full text-xs font-semibold ${
                    r.status === 'completed'
                      ? 'bg-emerald-100 text-emerald-800'
                      : r.status === 'waiting_approval'
                        ? 'bg-amber-100 text-amber-800'
                        : r.status === 'failed' || r.status === 'paused_budget'
                          ? 'bg-red-100 text-red-800'
                          : 'bg-sky-100 text-sky-800'
                  }`}
                >
                  {r.status}
                </span>
              </button>
            ))}
          </div>
        </div>

        <div className="lg:col-span-7 bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
          {!selected ? (
            <div className="text-sm text-slate-500">Select a workflow run to inspect steps and LLM telemetry.</div>
          ) : (
            <div className="space-y-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="font-bold text-slate-900">
                    {selected.workflow_name} <span className="text-xs font-mono text-slate-500">({selected.id})</span>
                  </h2>
                  <p className="text-xs text-slate-500">Idempotency: {selected.idempotency_key}</p>
                </div>
                {(selected.status === 'failed' || selected.status === 'running') && (
                  <button
                    onClick={() => recoverRun(selected.id)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-900 text-white text-xs"
                  >
                    <RotateCcw className="w-3 h-3" /> Resume from Checkpoint
                  </button>
                )}
              </div>

              {selected.error && (
                <div className="p-2.5 rounded bg-red-50 border border-red-200 text-xs text-red-800">{selected.error}</div>
              )}

              <div>
                <div className="text-xs font-semibold text-slate-600 uppercase mb-2">Step Execution Timeline</div>
                <div className="space-y-1.5">
                  {selected.steps.map((s) => (
                    <div key={s.id} className="flex items-center justify-between text-xs p-2 rounded bg-slate-50 border border-slate-200">
                      <div>
                        <span className="font-semibold text-slate-800">{s.step_name}</span>
                        <span className="text-slate-400 ml-2">attempt {s.attempt}</span>
                      </div>
                      <div className="flex items-center gap-3">
                        <span className="text-slate-500">{s.latency_ms}ms</span>
                        <span className="px-2 py-0.5 rounded bg-white border border-slate-200 font-medium">{s.status}</span>
                      </div>
                    </div>
                  ))}
                  {selected.steps.length === 0 && <div className="text-xs text-slate-400">No step records (seeded summary run).</div>}
                </div>
              </div>

              <div>
                <div className="text-xs font-semibold text-slate-600 uppercase mb-2">LLM Calls ({selected.llm_calls.length})</div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="text-slate-500 border-b border-slate-200">
                      <tr>
                        <th className="py-1.5">Agent</th>
                        <th>Prompt</th>
                        <th>Model</th>
                        <th>Tokens</th>
                        <th>Latency</th>
                        <th>Cost</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {selected.llm_calls.map((c) => (
                        <tr key={c.id}>
                          <td className="py-1.5 font-medium">{c.agent_name}</td>
                          <td>{c.prompt_version}</td>
                          <td>{c.model}</td>
                          <td>{c.input_tokens}/{c.output_tokens}</td>
                          <td>{c.latency_ms}ms</td>
                          <td>${Number(c.cost_usd).toFixed(6)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="grid md:grid-cols-2 gap-5">
        <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
          <h3 className="font-semibold text-slate-900 mb-3 text-sm">Cost &amp; Latency by Agent</h3>
          <table className="w-full text-xs text-left">
            <thead className="text-slate-500 border-b border-slate-200">
              <tr>
                <th className="py-2">Agent</th>
                <th>Calls</th>
                <th>Tokens (In/Out)</th>
                <th>Avg Latency</th>
                <th>Cost</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {agentCosts.map((row) => (
                <tr key={row.group}>
                  <td className="py-2 font-medium">{row.group}</td>
                  <td>{row.calls}</td>
                  <td>{row.input_tokens}/{row.output_tokens}</td>
                  <td>{row.avg_latency_ms ?? '-'}ms</td>
                  <td>${row.cost_usd.toFixed(6)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
          <h3 className="font-semibold text-slate-900 mb-3 text-sm">Publishing Outbox (Recent)</h3>
          <table className="w-full text-xs text-left">
            <thead className="text-slate-500 border-b border-slate-200">
              <tr>
                <th className="py-2">Channel</th>
                <th>Status</th>
                <th>Mode</th>
                <th>External ID</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {outbox.slice(0, 8).map((ev) => (
                <tr key={ev.id}>
                  <td className="py-2 font-medium">{ev.channel}</td>
                  <td>
                    <span className="px-2 py-0.5 rounded bg-slate-100 font-medium">{ev.status}</span>
                  </td>
                  <td>{ev.adapter_mode}</td>
                  <td className="font-mono text-slate-500">{ev.external_id || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
