import { NextRequest, NextResponse } from 'next/server';

export const dynamic = 'force-dynamic';
export const maxDuration = 120;

const API_BASE = process.env.API_INTERNAL_URL || 'http://localhost:8000';

async function portalProxy(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const token = req.cookies.get('gos_client_token')?.value;
  if (!token) {
    return NextResponse.json({ detail: 'Not signed into a client portal session' }, { status: 401 });
  }

  const { path } = await context.params;
  const targetPath = path.join('/');
  const search = req.nextUrl.search || '';
  const targetUrl = `${API_BASE}/api/v1/portal/${targetPath}${search}`;

  const headers = new Headers();
  headers.set('Authorization', `Bearer ${token}`);
  const ct = req.headers.get('content-type');
  if (ct) headers.set('content-type', ct);

  const method = req.method;
  const body = method === 'GET' || method === 'HEAD' ? undefined : await req.text();

  try {
    const upstream = await fetch(targetUrl, {
      method,
      headers,
      body,
      cache: 'no-store',
      signal: AbortSignal.timeout(120_000),
    });
    const respCt = upstream.headers.get('content-type') || 'application/json';
    const raw = await upstream.arrayBuffer();
    return new NextResponse(raw, {
      status: upstream.status,
      headers: { 'content-type': respCt },
    });
  } catch {
    return NextResponse.json(
      { detail: 'Growth OS API is unavailable' },
      { status: 502 },
    );
  }
}

export const GET = portalProxy;
export const POST = portalProxy;
