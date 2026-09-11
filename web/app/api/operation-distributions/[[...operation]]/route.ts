import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { acknowledgeCommand, canConfirmDistribution, canReadDistributionOverview, canReadDistributions, isDistributionId as isUuid } from '@/lib/operation-distributions';
import { proxyUpstream } from '@/lib/upstream';

type Context = { params: Promise<{ operation?: string[] }> };
const MAX_REQUEST_BYTES = 512 * 1024;
function sameOrigin(request: Request): boolean {
  const origin = request.headers.get('origin');
  if (!origin || origin === 'null') return false;
  try {
    const url = new URL(request.url);
    if (!['http:', 'https:'].includes(url.protocol)) return false;
    const host = request.headers.get('host') ?? url.host;
    if (!host || /[\\/\s,@?#]/.test(host)) return false;
    const supplied = new URL(origin);
    return supplied.origin === origin && supplied.origin === new URL(`${url.protocol}//${host}`).origin;
  } catch { return false; }
}
async function forward(request: Request, context: Context): Promise<Response> {
  const write = request.method === 'POST';
  if (write && !sameOrigin(request)) return NextResponse.json({ detail: 'invalid_distribution_origin' }, { status: 403 });
  if (write && request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') return NextResponse.json({ detail: 'json_required' }, { status: 415 });
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  if (!canReadDistributions(identity.role) || (write && !canConfirmDistribution(identity.role))) return NextResponse.json({ detail: 'forbidden' }, { status: 403 });
  const parts = (await context.params).operation ?? [];
  const overview = parts.length === 0;
  const inbox = parts.length === 1 && parts[0] === 'inbox';
  const detail = parts.length === 1 && isUuid(parts[0]);
  const acknowledgement = parts.length === 2 && isUuid(parts[0]) && parts[1] === 'acknowledgements';
  if (!(overview || inbox || detail || acknowledgement) || (write && !acknowledgement)) return NextResponse.json({ detail: '지원하지 않는 배포 요청입니다.' }, { status: 404 });
  if (overview && !canReadDistributionOverview(identity.role)) return NextResponse.json({ detail: 'forbidden' }, { status: 403 });
  const query = new URL(request.url).searchParams;
  const allowed = write ? [] : detail ? ['storeId'] : overview ? ['cursor', 'limit'] : ['storeId', 'cursor', 'limit'];
  if ([...query.keys()].some((key) => !allowed.includes(key) || query.getAll(key).length !== 1)) return NextResponse.json({ detail: 'invalid_distribution_request' }, { status: 422 });
  const storeId = query.get('storeId');
  if ((storeId !== null && !isUuid(storeId)) || (!write && (inbox || acknowledgement || (detail && !canReadDistributionOverview(identity.role))) && !storeId)
    || (query.has('cursor') && !(query.get('cursor')!.length >= 1 && query.get('cursor')!.length <= 2048))
    || (query.has('limit') && (!/^\d+$/.test(query.get('limit')!) || Number(query.get('limit')) < 1 || Number(query.get('limit')) > 100))) return NextResponse.json({ detail: 'invalid_distribution_request' }, { status: 422 });
  if (storeId !== null) query.set('storeId', storeId.toLowerCase());
  let body;
  if (write) {
    if (Number(request.headers.get('content-length')) > MAX_REQUEST_BYTES) return NextResponse.json({ detail: 'distribution_request_too_large' }, { status: 413 });
    const raw = await request.text().catch(() => null);
    if (raw !== null && Buffer.byteLength(raw, 'utf8') > MAX_REQUEST_BYTES) return NextResponse.json({ detail: 'distribution_request_too_large' }, { status: 413 });
    let payload: unknown;
    try { payload = raw === null ? null : JSON.parse(raw); } catch { payload = null; }
    body = acknowledgeCommand(payload);
    if (!body) return NextResponse.json({ detail: 'invalid_distribution_request' }, { status: 422 });
  }
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) return NextResponse.json({ detail: 'declaration_inbox_not_configured' }, { status: 503 });
  const path = inbox ? '/distribution-inbox' : `/distributions${overview ? '' : `/${encodeURIComponent(parts[0].toLowerCase())}${acknowledgement ? '/acknowledgements' : ''}`}`;
  const response = await proxyUpstream(`${apiUrl.replace(/\/$/, '')}/v1/operations${path}${query.size ? `?${query}` : ''}`, {
    method: request.method, headers: { authorization: `Bearer ${identity.accessToken}`, ...(write ? { 'content-type': 'application/json' } : {}) },
    ...(write ? { body: JSON.stringify(body) } : {}),
  });
  response.headers.set('cache-control', 'no-store');
  return response;
}
export const GET = forward;
export const POST = forward;
