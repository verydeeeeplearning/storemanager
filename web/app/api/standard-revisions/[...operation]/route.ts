import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { isUuid } from '@/lib/bff-input';
import { decisionCommand, documentUploadCommand, revisionCommand, sourceCommand } from '@/lib/document-revisions';
import { proxyUpstream } from '@/lib/upstream';

type Context = { params: Promise<{ operation: string[] }> };
function target(method: string, parts: string[]) {
  if (method === 'GET' && parts.length === 1) {
    if (parts[0] === 'documents') return { path: '/v1/operations/standard-revisions/documents' };
    if (parts[0] === 'requests') return { path: '/v1/operations/standard-revisions/requests' };
    if (parts[0] === 'reviews') return { path: '/v1/operations/standard-revisions/reviews' };
    if (parts[0] === 'withdrawn-sources') return { path: '/v1/operations/standard-revisions/withdrawn-sources' };
  }
  if (method === 'GET' && parts.length === 2 && isUuid(parts[1])) {
    if (parts[0] === 'documents') return { path: `/v1/operations/standard-revisions/documents/${parts[1]}` };
    if (parts[0] === 'jobs') return { path: `/v1/knowledge/ingest-jobs/${parts[1]}` };
  }
  if (method === 'POST' && parts.length === 1) {
    if (parts[0] === 'sources') return { path: '/v1/operations/standard-revisions/sources', parse: sourceCommand };
    if (parts[0] === 'requests') return { path: '/v1/operations/standard-revisions/requests', parse: revisionCommand };
    if (parts[0] === 'upload') return { path: '/v1/knowledge/documents', parse: documentUploadCommand };
  }
  if (parts.length === 3 && parts[0] === 'reviews' && isUuid(parts[1])) {
    if (method === 'POST' && parts[2] === 'decisions') return { path: `/v1/operations/standard-revisions/reviews/${parts[1]}/decisions`, parse: decisionCommand };
    if (method === 'GET' && parts[2] === 'successor') return { path: `/v1/operations/standard-revisions/reviews/${parts[1]}/successor` };
  }
  return null;
}
async function forward(request: Request, context: Context) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  if (!['owner', 'hq_admin'].includes(identity.role)) return NextResponse.json({ detail: 'forbidden' }, { status: 403 });
  const url = new URL(request.url);
  if (url.search) return NextResponse.json({ detail: 'invalid_query' }, { status: 422 });
  const parts = (await context.params).operation;
  const route = target(request.method, parts);
  if (!route) return NextResponse.json({ detail: 'not_found' }, { status: 404 });
  let body: unknown;
  if ('parse' in route && route.parse) {
    const host = request.headers.get('host') ?? url.host;
    const origin = request.headers.get('origin');
    if (!host || /[\\/\s,@?#]/.test(host) || origin !== `${url.protocol}//${host}`) {
      return NextResponse.json({ detail: 'invalid_origin' }, { status: 403 });
    }
    if (request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') return NextResponse.json({ detail: 'json_required' }, { status: 415 });
    const maxBytes = parts[0] === 'upload' ? 14 * 1024 * 1024 : 512 * 1024;
    if (Number(request.headers.get('content-length') ?? 0) > maxBytes) return NextResponse.json({ detail: 'request_too_large' }, { status: 413 });
    const raw = await request.text().catch(() => null);
    if (raw === null || Buffer.byteLength(raw, 'utf8') > maxBytes) return NextResponse.json({ detail: 'request_too_large' }, { status: 413 });
    try { body = route.parse(JSON.parse(raw)); } catch { body = null; }
    if (body === null) return NextResponse.json({ detail: 'invalid_document_revision' }, { status: 422 });
  }
  const upstream = process.env.STOREOS_API_URL;
  if (!upstream || !identity.accessToken) return NextResponse.json({ detail: 'document_revision_not_configured' }, { status: 503 });
  const result = await proxyUpstream(`${upstream.replace(/\/$/, '')}${route.path}`, {
    method: request.method, headers: { authorization: `Bearer ${identity.accessToken}`,
      ...(body === undefined ? {} : { 'content-type': 'application/json' }) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  result.headers.set('cache-control', 'no-store');
  return result;
}
export const GET = forward;
export const POST = forward;
