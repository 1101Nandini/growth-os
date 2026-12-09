export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const clean = path.startsWith('/') ? path.slice(1) : path;
  const res = await fetch(`/api/proxy/${clean}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
    cache: 'no-store',
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) msg = typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail);
    } catch {
      // ignore parse failure
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export function logoProxyUrl(logoUrl: string | null, slug: string): string {
  if (logoUrl && (logoUrl.startsWith('http://') || logoUrl.startsWith('https://'))) {
    return logoUrl;
  }
  if (logoUrl && logoUrl.startsWith('/api/v1/')) {
    return '/api/proxy/' + logoUrl.slice('/api/v1/'.length);
  }
  return `/api/proxy/admin/logos/${slug}.svg`;
}
