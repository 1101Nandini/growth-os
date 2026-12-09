'use client';

import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { ArrowRight } from 'lucide-react';
import { AppShell } from '@/components/AppShell';
import { apiFetch } from '@/lib/api';
import type { ClientSummary } from '@/lib/types';

export default function PortalPreviewPage() {
  const router = useRouter();
  const [clients, setClients] = useState<ClientSummary[]>([]);
  const [selected, setSelected] = useState('');
  const [loading, setLoading] = useState(true);
  const [signingIn, setSigningIn] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    apiFetch<ClientSummary[]>('clients')
      .then((roster) => {
        const available = roster.filter((client) => client.status === 'active');
        setClients(available);
        setSelected(available[0]?.id ?? '');
      })
      .catch((failure: Error) => setError(failure.message))
      .finally(() => setLoading(false));
  }, []);

  async function preview(event: React.FormEvent) {
    event.preventDefault();
    setError('');
    setSigningIn(true);
    try {
      const response = await fetch('/api/auth/client-preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ client_id: selected }),
      });
      if (!response.ok) throw new Error('The portal could not be opened.');
      router.push('/portal');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The portal could not be opened.');
      setSigningIn(false);
    }
  }

  return (
    <AppShell>
      <h1 className="mb-6 text-2xl font-bold tracking-tight text-slate-950 sm:text-3xl">Portal preview</h1>
      <form onSubmit={preview} className="max-w-md space-y-4 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
        {clients.length > 1 ? (
          <label className="block space-y-2 text-sm font-medium text-slate-900">
            <span>Client</span>
            <select value={selected} onChange={(event) => setSelected(event.target.value)} disabled={signingIn}
              className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 disabled:opacity-60">
              {clients.map((client) => <option key={client.id} value={client.id}>{client.name}</option>)}
            </select>
          </label>
        ) : <p className="text-sm font-medium text-slate-900">
          {loading ? 'Loading clients…' : clients[0]?.name ?? 'Add a client to open a portal.'}
        </p>}
        {error && <p role="alert" className="text-sm text-red-800">{error}</p>}
        <button type="submit" disabled={!selected || signingIn}
          className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-50">
          {signingIn ? 'Opening…' : 'Open portal'} <ArrowRight className="size-4" aria-hidden="true" />
        </button>
      </form>
    </AppShell>
  );
}
