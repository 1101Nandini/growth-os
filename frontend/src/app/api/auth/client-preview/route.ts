import { NextRequest, NextResponse } from 'next/server';

const API_BASE = process.env.API_INTERNAL_URL || 'http://localhost:8000';
const OPERATOR_KEY = process.env.OPERATOR_API_KEY || 'replace-this-before-demo';

export async function POST(req: NextRequest) {
  if (process.env.ENABLE_DEMO_OPERATOR !== 'true') {
    return NextResponse.json({ detail: 'Operator preview is disabled' }, { status: 404 });
  }
  if (req.headers.get('sec-fetch-site') === 'cross-site') {
    return NextResponse.json({ detail: 'Cross-site writes are disabled' }, { status: 403 });
  }
  const body = await req.text();
  const upstream = await fetch(`${API_BASE}/api/v1/auth/client-preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Operator-Key': OPERATOR_KEY },
    body,
    cache: 'no-store',
  });

  const data = await upstream.json();
  if (!upstream.ok) {
    return NextResponse.json(data, { status: upstream.status });
  }

  const res = NextResponse.json({
    client_id: data.client_id,
    slug: data.slug,
    name: data.name,
  });
  res.cookies.set('gos_client_token', data.access_token, {
    httpOnly: true,
    sameSite: 'lax',
    path: '/',
    maxAge: 7 * 86400,
  });
  return res;
}
