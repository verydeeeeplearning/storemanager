import {
  managerCaseId,
  managerError,
  managerRequestMaxBytes,
  proxyManagerJson,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ membershipId: string }> };
const ROLES = new Set(['owner', 'hq_admin', 'store_manager', 'staff', 'auditor']);
const CONFLICTS = new Set([
  'membership_role_conflict', 'membership_not_active',
  'membership_scope_change_requires_explicit_grant', 'membership_role_already_granted',
  'last_tenant_owner',
]);

function isSameOrigin(request: Request): boolean {
  const origin = request.headers.get('origin');
  if (!origin || origin === 'null') return false;
  try {
    const url = new URL(request.url);
    if (!['http:', 'https:'].includes(url.protocol)) return false;
    // Standalone uses its bind address in Request.url; the proxy preserves Host.
    // Client-controlled x-forwarded-host must never establish same-origin authority.
    const host = request.headers.get('host') ?? url.host;
    if (!host || /[\\/\s,@?#]/.test(host)) return false;
    return new URL(origin).origin === origin && origin === new URL(`${url.protocol}//${host}`).origin;
  } catch {
    return false;
  }
}

/** Only a known conflict token crosses this boundary; stop reading at 4 KiB. */
async function conflictCode(response: Response): Promise<string | null> {
  if (response.status !== 409 || !response.headers.get('content-type')?.includes('application/json')
    || Number(response.headers.get('content-length') ?? 0) > 4096) return null;
  const reader = response.body?.getReader();
  if (!reader) return null;
  let text = '';
  let bytes = 0;
  const decoder = new TextDecoder();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > 4096) return null;
      text += decoder.decode(value, { stream: true });
    }
    const payload: unknown = JSON.parse(text + decoder.decode());
    const detail = typeof payload === 'object' && payload !== null
      ? (payload as Record<string, unknown>).detail : null;
    return typeof detail === 'string' && CONFLICTS.has(detail) ? detail : null;
  } catch {
    return null;
  } finally {
    void reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

export async function POST(request: Request, { params }: Context) {
  if (!isSameOrigin(request)) {
    return managerError(403, 'invalid_member_role_origin', '요청한 화면을 확인할 수 없습니다.', false,
      '구성원 명부를 다시 열어 주세요.');
  }
  if (request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') {
    return managerError(415, 'invalid_member_role_content_type', '요청 형식이 올바르지 않습니다.', false,
      '구성원 명부에서 다시 요청해 주세요.');
  }
  const membershipId = managerCaseId((await params).membershipId);
  let body: unknown;
  try {
    const text = await request.text();
    body = Buffer.byteLength(text, 'utf8') <= managerRequestMaxBytes ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  const input = typeof body === 'object' && body !== null && !Array.isArray(body)
    ? body as Record<string, unknown> : null;
  const reason = typeof input?.reason === 'string' ? input.reason.trim() : '';
  const expectedRole = input?.expectedRole;
  const role = input?.role;
  if (!membershipId || !input || Object.keys(input).some((key) => !['expectedRole', 'role', 'reason'].includes(key))
    || typeof expectedRole !== 'string' || !ROLES.has(expectedRole)
    || typeof role !== 'string' || !ROLES.has(role) || !reason || reason.length > 500) {
    return managerError(422, 'invalid_member_role', '변경 대상과 역할, 이유를 확인해 주세요.', false,
      '구성원 명부에서 대상을 선택하고 새 역할과 변경 이유를 입력해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  let conflict: string | null = null;
  const response = await proxyManagerJson({
    ...context,
    path: `/v1/control/members/${membershipId}/role`,
    requestSignal: request.signal,
    body: { expectedRole, role, reason },
    fetchImpl: async (url, init) => {
      const upstream = await fetch(url, init);
      // The shared proxy never consumes 409 bodies. Preserve its auth, timeout,
      // status and trace handling while retaining only this route's known token.
      conflict = await conflictCode(upstream);
      return upstream;
    },
  });
  if (response.status === 409 && conflict) {
    const safe = await response.json();
    return managerError(409, conflict, '현재 소속에 적용할 수 없는 역할 변경입니다.', false,
      '명부를 다시 불러와 현재 역할과 소속을 확인해 주세요.', safe.trace_ref);
  }
  return response;
}
