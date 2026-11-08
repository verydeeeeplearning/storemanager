import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from './auth';
import { hasSameOrigin, isUuid } from './bff-input';
import { settlementCommand, settlementCorrectionCommand, settlementDate, settlementSettingsCommand } from './settlement';
import { proxyUpstream } from './upstream';

export async function forwardSettlement(request: Request, input: {
  method: 'GET' | 'POST' | 'PATCH'; path: string; query?: readonly string[];
}): Promise<Response> {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: 'unauthorized' }, { status: 401 });
  const api = process.env.STOREOS_API_URL;
  if (!api || !identity.accessToken) return NextResponse.json({ detail: 'settlement_not_configured' }, { status: 503 });
  const incoming = new URL(request.url).searchParams;
  const search = new URLSearchParams();
  for (const [name, value] of incoming) {
    if (!input.query?.includes(name) || search.has(name) || !(name === 'store_id' ? isUuid(value) : settlementDate(value))) {
      return NextResponse.json({ detail: 'invalid_query' }, { status: 422 });
    }
    search.set(name, value);
  }
  if (input.query?.some((name) => !search.has(name))) return NextResponse.json({ detail: 'invalid_query' }, { status: 422 });
  let body: unknown;
  if (input.method !== 'GET') {
    if (!hasSameOrigin(request)) return NextResponse.json({ detail: 'invalid_origin' }, { status: 403 });
    if (request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') return NextResponse.json({ detail: 'json_required' }, { status: 415 });
    if (Number(request.headers.get('content-length') ?? 0) > 4096) return NextResponse.json({ detail: 'request_too_large' }, { status: 413 });
    const raw = await request.text().catch(() => null);
    if (raw === null || Buffer.byteLength(raw, 'utf8') > 4096) return NextResponse.json({ detail: 'request_too_large' }, { status: 413 });
    try { body = input.method === 'PATCH' ? settlementSettingsCommand(JSON.parse(raw))
      : input.path === '/v1/finance/settlement-corrections' ? settlementCorrectionCommand(JSON.parse(raw))
        : settlementCommand(JSON.parse(raw)); }
    catch { body = null; }
    if (!body) return NextResponse.json({ detail: 'invalid_settlement' }, { status: 422 });
  }
  const response = await proxyUpstream(`${api.replace(/\/$/, '')}${input.path}${search.size ? `?${search}` : ''}`, {
    method: input.method, headers: { authorization: `Bearer ${identity.accessToken}`, ...(body ? { 'content-type': 'application/json' } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  response.headers.set('cache-control', 'no-store');
  return response;
}
