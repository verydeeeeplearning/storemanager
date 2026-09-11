import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { boundedText } from '@/lib/bff-input';
import { isDistributionId as isUuid } from '@/lib/operation-distributions';
import { draftCreateCommand, draftEditCommand, publicationCommand, reviewCommand } from '@/lib/operation-standards';
import { proxyUpstream } from '@/lib/upstream';

type Context = { params: Promise<{ operation?: string[] }> };
type Target = { path: string; parse?: (value: unknown) => unknown };
const MAX_REQUEST_BYTES = 512 * 1024;

function sameOrigin(request: Request): boolean {
  const origin = request.headers.get('origin');
  if (!origin || origin === 'null') return false;
  try {
    const url = new URL(request.url);
    if (!['http:', 'https:'].includes(url.protocol)) return false;
    // Standalone can bind 0.0.0.0; use the preserved Host, never forwarded host.
    const host = request.headers.get('host') ?? url.host;
    if (!host || /[\\/\s,@?#]/.test(host)) return false;
    const supplied = new URL(origin);
    return supplied.origin === origin && supplied.origin === new URL(`${url.protocol}//${host}`).origin;
  } catch { return false; }
}

function target(method: string, parts: readonly string[], query: URLSearchParams): Target | null {
  if (method === 'GET' && parts.length === 1 && parts[0] === 'head') {
    const kind = query.get('operationKind'); const storeId = query.get('storeId');
    if (Array.from(query.keys()).some((key) => !['operationKind', 'storeId'].includes(key))
      || query.getAll('operationKind').length !== 1 || query.getAll('storeId').length > 1
      || !boundedText(kind, 100) || (storeId !== null && !isUuid(storeId))) return null;
    const allowed = new URLSearchParams({ operationKind: kind! });
    if (storeId !== null) allowed.set('storeId', storeId);
    return { path: `/v1/operations/standards/head?${allowed}` };
  }
  if (query.size > 0) return null;
  if (method === 'GET' && parts.length === 3 && parts[0] === 'sources'
    && isUuid(parts[1]) && /^[1-9]\d*$/.test(parts[2]) && Number.isSafeInteger(Number(parts[2]))) {
    return { path: `/v1/operations/standards/sources/${encodeURIComponent(parts[1])}/${parts[2]}` };
  }
  if (method === 'POST' && parts.length === 1 && parts[0] === 'drafts') {
    return { path: '/v1/operations/standards/drafts', parse: draftCreateCommand };
  }
  if (parts[0] !== 'drafts' || !isUuid(parts[1])) return null;
  const id = encodeURIComponent(parts[1]);
  if (parts.length === 2 && method === 'GET') return { path: `/v1/operations/standards/drafts/${id}` };
  if (parts.length === 3 && method === 'GET' && parts[2] === 'publication') {
    return { path: `/v1/operations/standards/drafts/${id}/publication` };
  }
  if (parts.length === 2 && method === 'PUT') return { path: `/v1/operations/standards/drafts/${id}`, parse: draftEditCommand };
  if (parts.length === 3 && method === 'POST' && parts[2] === 'reviews') {
    return { path: `/v1/operations/standards/drafts/${id}/reviews`, parse: reviewCommand };
  }
  if (parts.length === 3 && method === 'POST' && parts[2] === 'publish') {
    return { path: `/v1/operations/standards/drafts/${id}/publish`, parse: publicationCommand };
  }
  return null;
}

async function forward(request: Request, context: Context): Promise<Response> {
  if (request.method !== 'GET') {
    if (!sameOrigin(request)) return NextResponse.json({ detail: 'invalid_authoring_origin' }, { status: 403 });
    if (request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') {
      return NextResponse.json({ detail: 'json_required' }, { status: 415 });
    }
  }
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  if (!['owner', 'hq_admin'].includes(identity.role)) {
    return NextResponse.json({ detail: 'forbidden' }, { status: 403 });
  }
  const parts = (await context.params).operation ?? [];
  const route = target(request.method, parts, new URL(request.url).searchParams);
  if (!route) {
    return NextResponse.json({ detail: '지원하지 않는 기준 요청입니다.' }, { status: 404 });
  }
  let body: unknown;
  if (route.parse) {
    const declaredLength = request.headers.get('content-length');
    if (declaredLength !== null && Number(declaredLength) > MAX_REQUEST_BYTES) {
      return NextResponse.json({ detail: 'authoring_request_too_large' }, { status: 413 });
    }
    const raw = await request.text().catch(() => null);
    if (raw !== null && Buffer.byteLength(raw, 'utf8') > MAX_REQUEST_BYTES) {
      return NextResponse.json({ detail: 'authoring_request_too_large' }, { status: 413 });
    }
    let payload: unknown;
    try { payload = raw === null ? null : JSON.parse(raw); } catch { payload = null; }
    body = route.parse(payload);
    if (body === null) return NextResponse.json({ detail: 'invalid_or_incomplete_work_plan' }, { status: 422 });
  }
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json({ detail: 'headquarters_authoring_not_configured' }, { status: 503 });
  }
  // Identity and tenant come from the verified token; caller fields cannot supply them.
  const response = await proxyUpstream(`${apiUrl.replace(/\/$/, '')}${route.path}`, {
    method: request.method,
    headers: { authorization: `Bearer ${identity.accessToken}`, ...(body === undefined ? {} : { 'content-type': 'application/json' }) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  response.headers.set('cache-control', 'no-store');
  return response;
}

export const GET = forward;
export const POST = forward;
export const PUT = forward;
