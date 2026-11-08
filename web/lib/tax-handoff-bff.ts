import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { boundedText, hasSameOrigin, isUuid } from '@/lib/bff-input';
import { taxOriginalContentType } from '@/lib/tax-handoff';
import { proxyUpstream } from '@/lib/upstream';

/**
 * 세무 담당자 전달 파일 BFF 공용 전달 함수 (P71-F027).
 *
 * 🔒 읽기 전용이다. 질의 인자는 이름별로 다시 검증하고 모르는 이름과 중복은 거절한다.
 * 🔒 역할 판정은 하지 않는다. 역할, 매장 범위, 유료 기능은 백엔드가 같은 트랜잭션에서 판정하고
 *    BFF는 그 결과(403)를 그대로 돌려준다. BFF가 역할 표를 따로 가지면 두 곳이 갈라진다.
 * 🔒 파일은 바이트 그대로 전달한다. 본문을 문자열로 읽으면 UTF-8 BOM이 사라져 표 계산
 *    프로그램에서 한글이 깨지므로 `proxyUpstream`(문자열 전달)을 쓰지 않는다.
 */

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const ALLOWED = ['store_id', 'period_start', 'period_end'] as const;
const FILE_TIMEOUT_MS = 20_000;

type Input = {
  /** 업스트림 경로. 센서가 `path:` 이름 인자를 읽으므로 리터럴로 넘긴다. */
  path: string;
  /** 참이면 CSV 바이트를 그대로 전달한다. */
  binary?: boolean;
  query?: 'period' | 'store' | 'none';
};

function safeQuery(request: Request, kind: Input['query'] = 'period'): string | null {
  const allowed: readonly string[] = kind === 'none' ? [] : kind === 'store' ? ['store_id'] : ALLOWED;
  const incoming = new URL(request.url).searchParams;
  const out = new URLSearchParams();
  for (const [name, value] of incoming) {
    if (!allowed.includes(name) || out.has(name)) return null;
    const valid = name === 'store_id' ? isUuid(value) : DATE.test(value);
    if (!valid) return null;
    out.set(name, value);
  }
  return allowed.every((name) => out.has(name)) ? out.toString() : null;
}

function passHeaders(upstream: Response): Headers {
  const headers = new Headers();
  for (const name of ['content-type', 'content-disposition', 'x-content-sha256', 'x-packet-fingerprint']) {
    const value = upstream.headers.get(name);
    if (value) headers.set(name, value);
  }
  headers.set('cache-control', 'no-store');
  return headers;
}

export async function forwardTaxHandoff(request: Request, input: Input): Promise<NextResponse> {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  const api = process.env.STOREOS_API_URL;
  if (!api || !identity.accessToken) {
    return NextResponse.json({ detail: 'tax_handoff_not_configured' }, { status: 503 });
  }
  const query = safeQuery(request, input.query);
  if (query === null) return NextResponse.json({ detail: 'invalid_query' }, { status: 422 });
  const url = `${api.replace(/\/$/, '')}${input.path}${query ? `?${query}` : ''}`;
  const headers = { authorization: `Bearer ${identity.accessToken}` };

  if (!input.binary) {
    const response = await proxyUpstream(url, { method: 'GET', headers });
    response.headers.set('cache-control', 'no-store');
    return response;
  }

  let upstream: Response;
  try {
    upstream = await fetch(url, {
      method: 'GET',
      headers,
      cache: 'no-store',
      signal: AbortSignal.timeout(FILE_TIMEOUT_MS),
    });
  } catch {
    return NextResponse.json({ detail: '운영 API에 연결할 수 없습니다.' }, { status: 502 });
  }
  if (!upstream.ok) {
    // 오류 본문은 새로 쓴다. 상태만 전달하고 업스트림 문구를 그대로 내보내지 않는다.
    return NextResponse.json(
      { detail: 'tax_handoff_upstream_error' },
      { status: upstream.status, headers: { 'cache-control': 'no-store' } },
    );
  }
  return new NextResponse(await upstream.arrayBuffer(), {
    status: upstream.status,
    headers: passHeaders(upstream),
  });
}

export type TaxHandoffMutationOperation = 'recipient' | 'policy' | 'link' | 'link-change' | 'prepare' | 'approve' | 'report' | 'revoke' | 'upload' | 'original-retry';
const BODY_FIELDS: Record<Exclude<TaxHandoffMutationOperation, 'upload'>, readonly string[]> = {
  recipient: ['store_id', 'recipient_ref', 'display_name'],
  policy: ['store_id', 'policy_ref', 'period_start', 'period_end', 'required_kinds', 'approval_valid_for_seconds'],
  link: ['store_id', 'link_ref', 'track_id', 'kind_key', 'period_start', 'period_end'],
  'link-change': ['store_id', 'change_ref', 'expected_version', 'active', 'reason'],
  prepare: ['store_id', 'packet_ref', 'recipient_ref', 'period_start', 'period_end'],
  approve: ['store_id', 'approval_ref', 'expected_fingerprint'],
  report: ['store_id', 'approval_ref', 'report_ref', 'expected_fingerprint', 'handed_over_at'],
  revoke: ['store_id'],
  'original-retry': ['store_id'],
};
const day = (value: unknown): value is string => typeof value === 'string' && DATE.test(value) && Number.isFinite(Date.parse(value));
const digest = (value: unknown): value is string => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);

function mutationCommand(value: unknown, operation: TaxHandoffMutationOperation): Record<string, unknown> | null {
  if (operation === 'upload') {
    if (value === null || typeof value !== 'object' || Array.isArray(value)) return null;
    const v = value as Record<string, unknown>;
    const filename = boundedText(v.filename, 300);
    if (Object.keys(v).some((key) => !['storeId', 'filename', 'contentType', 'contentBase64', 'uploaderContext'].includes(key))
      || !isUuid(v.storeId) || !filename || !taxOriginalContentType(filename)
      || v.contentType !== taxOriginalContentType(filename)
      || typeof v.contentBase64 !== 'string' || !v.contentBase64.length || v.contentBase64.length > 28 * 1024 * 1024
      || !/^[A-Za-z0-9+/]*={0,2}$/.test(v.contentBase64) || !boundedText(v.uploaderContext, 2000)) return null;
    return { storeId: v.storeId, filename, contentType: v.contentType,
      contentBase64: v.contentBase64, uploaderContext: v.uploaderContext };
  }
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return null;
  const v = value as Record<string, unknown>;
  if (!isUuid(v.store_id) || Object.keys(v).some((key) => !BODY_FIELDS[operation].includes(key))) return null;
  const store_id = v.store_id;
  if (operation === 'revoke' || operation === 'original-retry') return { store_id };
  if (operation === 'link-change') {
    const reason = boundedText(v.reason, 1000);
    return isUuid(v.change_ref) && Number.isSafeInteger(v.expected_version)
      && Number(v.expected_version) >= 0 && Number(v.expected_version) < 2147483647
      && typeof v.active === 'boolean' && reason
      ? { store_id, change_ref: v.change_ref, expected_version: v.expected_version, active: v.active, reason } : null;
  }
  if (operation === 'recipient') {
    const name = boundedText(v.display_name, 200);
    return isUuid(v.recipient_ref) && name ? { store_id, recipient_ref: v.recipient_ref, display_name: name } : null;
  }
  if (operation === 'prepare' || operation === 'policy' || operation === 'link') {
    if (!day(v.period_start) || !day(v.period_end)) return null;
    const period = { store_id, period_start: v.period_start, period_end: v.period_end };
    if (operation === 'prepare') return isUuid(v.packet_ref) && isUuid(v.recipient_ref)
      ? { ...period, packet_ref: v.packet_ref, recipient_ref: v.recipient_ref } : null;
    if (operation === 'link') {
      const kind = boundedText(v.kind_key, 64);
      return isUuid(v.link_ref) && isUuid(v.track_id) && kind
        ? { ...period, link_ref: v.link_ref, track_id: v.track_id, kind_key: kind } : null;
    }
    if (!isUuid(v.policy_ref) || !Array.isArray(v.required_kinds) || v.required_kinds.length > 128
      || !Number.isSafeInteger(v.approval_valid_for_seconds) || Number(v.approval_valid_for_seconds) < 60
      || Number(v.approval_valid_for_seconds) > 604800) return null;
    const kinds = v.required_kinds.map((kind) => boundedText(kind, 64));
    if (kinds.some((kind) => kind === null) || new Set(kinds).size !== kinds.length) return null;
    return { ...period, policy_ref: v.policy_ref, required_kinds: kinds, approval_valid_for_seconds: v.approval_valid_for_seconds };
  }
  if (!isUuid(v.approval_ref) || !digest(v.expected_fingerprint)) return null;
  const approval = { store_id, approval_ref: v.approval_ref, expected_fingerprint: v.expected_fingerprint };
  if (operation === 'approve') return approval;
  if (!isUuid(v.report_ref) || typeof v.handed_over_at !== 'string'
    || !/(?:Z|[+-]\d{2}:\d{2})$/.test(v.handed_over_at) || !Number.isFinite(Date.parse(v.handed_over_at))) return null;
  return { ...approval, report_ref: v.report_ref, handed_over_at: v.handed_over_at };
}

/** 쓰기는 검증한 필드만 새 본문으로 만들고 현재 권한 판정은 백엔드에 맡긴다. */
export async function forwardTaxHandoffMutation(request: Request, input: {
  path: string; operation: TaxHandoffMutationOperation;
}): Promise<Response> {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: 'unauthorized' }, { status: 401 });
  const api = process.env.STOREOS_API_URL;
  if (!api || !identity.accessToken) return NextResponse.json({ detail: 'tax_handoff_not_configured' }, { status: 503 });
  if (new URL(request.url).search) return NextResponse.json({ detail: 'invalid_query' }, { status: 422 });
  if (!hasSameOrigin(request)) return NextResponse.json({ detail: 'invalid_origin' }, { status: 403 });
  if (request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') {
    return NextResponse.json({ detail: 'json_required' }, { status: 415 });
  }
  const maxBytes = input.operation === 'upload' ? 29 * 1024 * 1024 : 64 * 1024;
  if (Number(request.headers.get('content-length') ?? 0) > maxBytes) return NextResponse.json({ detail: 'request_too_large' }, { status: 413 });
  const raw = await request.text().catch(() => null);
  if (raw === null || Buffer.byteLength(raw, 'utf8') > maxBytes) return NextResponse.json({ detail: 'request_too_large' }, { status: 413 });
  let body: Record<string, unknown> | null;
  try { body = mutationCommand(JSON.parse(raw), input.operation); } catch { body = null; }
  if (body === null) return NextResponse.json({ detail: 'invalid_tax_packet' }, { status: 422 });
  const revoke = input.operation === 'revoke';
  const query = revoke ? `?${new URLSearchParams({ store_id: String(body.store_id) })}` : '';
  const response = await proxyUpstream(`${api.replace(/\/$/, '')}${input.path}${query}`, {
    method: 'POST', headers: { authorization: `Bearer ${identity.accessToken}`, ...(!revoke ? { 'content-type': 'application/json' } : {}) },
    ...(!revoke ? { body: JSON.stringify(body) } : {}),
  });
  response.headers.set('cache-control', 'no-store');
  return response;
}
