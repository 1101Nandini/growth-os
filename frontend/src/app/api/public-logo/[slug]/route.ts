import { NextRequest, NextResponse } from 'next/server';

const API_BASE = process.env.API_INTERNAL_URL || 'http://localhost:8000';

export async function GET(_req: NextRequest, context: { params: Promise<{ slug: string }> }) {
  const { slug } = await context.params;
  const clean = slug.replace(/[^a-zA-Z0-9._-]/g, '');
  const upstream = await fetch(`${API_BASE}/api/v1/admin/logos/${clean}`, { cache: 'no-store' });
  const raw = await upstream.arrayBuffer();
  return new NextResponse(raw, {
    status: upstream.status,
    headers: { 'content-type': upstream.headers.get('content-type') || 'image/svg+xml' },
  });
}
