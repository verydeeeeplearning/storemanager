import { createHash } from 'node:crypto';
import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { hasSameOrigin, isUuid } from '@/lib/bff-input';
import { emptyReturnCommand, offboardingCommand, preparationCommand, returnReceiptCommand } from '@/lib/data-return';
import { proxyUpstream } from '@/lib/upstream';

type Context = { params: Promise<{ operation: string[] }> };
type Target = { path: string; parse?: (value: unknown) => unknown; receipt?: boolean; downloadId?: string };
function target(method: string, parts: string[], query: URLSearchParams): Target | null {
  if (parts[0] !== 'requests') return null;
  const base = '/v1/governance/offboarding';
  if (method === 'GET' && parts.length === 1 && query.size === 1 && isUuid(query.get('storeId'))) return { path: `${base}?storeId=${query.get('storeId')}` };
  if (query.size) return null;
  if (method === 'POST' && parts.length === 1) return { path: base, parse: offboardingCommand };
  if (!isUuid(parts[1])) return null;
  const request = `${base}/${parts[1]}`;
  if (method === 'GET' && parts.length === 2) return { path: request };
  if (method === 'POST' && parts.length === 3) {
    if (parts[2] === 'replacement') return { path: `${request}/replacement`, parse: emptyReturnCommand };
    if (['approve', 'activate'].includes(parts[2])) return { path: `${request}/${parts[2] === 'activate' ? 'effective' : 'approve'}`, parse: emptyReturnCommand };
    if (parts[2] === 'artifacts') return { path: `${request}/artifacts`, parse: preparationCommand };
    if (parts[2] === 'exported') return { path: `${request}/exported`, parse: returnReceiptCommand, receipt: true };
  }
  if (method === 'GET' && parts.length === 4 && parts[2] === 'artifacts' && isUuid(parts[3])) return { path: `${request}/artifacts/${parts[3]}`, downloadId: parts[3] };
  return null;
}
async function forward(request: Request, context: Context) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  if (!['owner', 'hq_admin'].includes(identity.role)) return NextResponse.json({ detail: 'forbidden' }, { status: 403 });
  const route = target(request.method, (await context.params).operation, new URL(request.url).searchParams);
  if (!route) return NextResponse.json({ detail: 'not_found' }, { status: 404 });
  let body: unknown;
  if (route.parse) {
    if (!hasSameOrigin(request)) return NextResponse.json({ detail: 'invalid_origin' }, { status: 403 });
    if (request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') return NextResponse.json({ detail: 'json_required' }, { status: 415 });
    if (Number(request.headers.get('content-length') ?? 0) > 16384) return NextResponse.json({ detail: 'request_too_large' }, { status: 413 });
    const raw = await request.text().catch(() => null);
    if (raw === null || Buffer.byteLength(raw, 'utf8') > 16384) return NextResponse.json({ detail: 'request_too_large' }, { status: 413 });
    try { body = route.parse(JSON.parse(raw)); } catch { body = null; }
    if (body === null) return NextResponse.json({ detail: 'invalid_data_return' }, { status: 422 });
  }
  const api = process.env.STOREOS_API_URL;
  if (!api || !identity.accessToken) return NextResponse.json({ detail: 'governance_not_configured' }, { status: 503 });
  const path = route.receipt ? `${route.path}?artifactRef=${encodeURIComponent((body as { artifactRef: string }).artifactRef)}` : route.path;
  const response = await proxyUpstream(`${api.replace(/\/$/, '')}${path}`, {
    method: request.method, headers: { authorization: `Bearer ${identity.accessToken}`,
      ...(body === undefined ? {} : { 'content-type': 'application/json' }) },
    ...(body === undefined ? {} : { body: JSON.stringify(route.receipt ? {} : body) }),
  });
  response.headers.set('cache-control', 'no-store');
  if (route.downloadId && response.ok) {
    const bytes = await response.clone().arrayBuffer();
    response.headers.set('content-disposition', `attachment; filename="store-return-${route.downloadId}.json"`);
    response.headers.set('x-content-sha256', createHash('sha256').update(Buffer.from(bytes)).digest('hex'));
  }
  return response;
}
export const GET = forward;
export const POST = forward;
