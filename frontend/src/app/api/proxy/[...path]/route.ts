import { NextRequest, NextResponse } from 'next/server';

export const dynamic = 'force-dynamic';
export const maxDuration = 120;

const API_BASE = process.env.API_INTERNAL_URL || 'http://localhost:8000';
const OPERATOR_KEY = process.env.OPERATOR_API_KEY || 'replace-this-before-demo';

async function proxyRequest(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const targetPath = path.join('/');
  if (process.env.ENABLE_DEMO_OPERATOR !== 'true' || path[0] === 'auth') {
    return NextResponse.json({ detail: 'Operator demo is disabled' }, { status: 404 });
  }
  if (req.method !== 'GET' && req.method !== 'HEAD' && req.headers.get('sec-fetch-site') === 'cross-site') {
    return NextResponse.json({ detail: 'Cross-site writes are disabled' }, { status: 403 });
  }
  const search = req.nextUrl.search || '';
  const targetUrl = `${API_BASE}/api/v1/${targetPath}${search}`;

  const headers = new Headers();
  headers.set('X-Operator-Key', OPERATOR_KEY);
  const contentType = req.headers.get('content-type');
  if (contentType) headers.set('content-type', contentType);
  const clientIdHeader = req.headers.get('x-client-id');
  if (clientIdHeader) headers.set('X-Client-ID', clientIdHeader);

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

    const respContentType = upstream.headers.get('content-type') || 'application/json';
    const rawBody = await upstream.arrayBuffer();
    return new NextResponse(rawBody, {
      status: upstream.status,
      headers: { 'content-type': respContentType },
    });
  } catch {
    return NextResponse.json(
      { detail: 'Growth OS API is unavailable' },
      { status: 502 },
    );
  }
}

export const GET = proxyRequest;
export const POST = proxyRequest;
export const PUT = proxyRequest;
export const PATCH = proxyRequest;
export const DELETE = proxyRequest;
