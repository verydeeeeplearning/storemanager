import {
  managerCaseId,
  managerError,
  managerRequestMaxBytes,
  proxyManagerJson,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ membershipId: string }> };

function isSameOrigin(request: Request): boolean {
  const origin = request.headers.get('origin');
  if (!origin || origin === 'null') return false;
  try {
    const url = new URL(request.url);
    if (!['http:', 'https:'].includes(url.protocol)) return false;
    // Next standalone may use its bind address in Request.url (our image binds
    // 0.0.0.0:8080). Use the actual HTTP Host with Next's resolved request scheme.
    // A proxy must preserve Host; an arbitrary x-forwarded-host is never authority.
    const host = request.headers.get('host') ?? url.host;
    if (!host || /[\\/\s,@?#]/.test(host)) return false;
    const targetOrigin = new URL(`${url.protocol}//${host}`).origin;
    const supplied = new URL(origin);
    return supplied.origin === origin && supplied.origin === targetOrigin;
  } catch {
    return false;
  }
}

export async function POST(request: Request, { params }: Context) {
  if (!isSameOrigin(request)) {
    return managerError(403, 'invalid_member_end_origin', '요청한 화면을 확인할 수 없습니다.', false,
      '구성원 명부를 다시 열어 주세요.');
  }
  if (request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') {
    return managerError(415, 'invalid_member_end_content_type', '요청 형식이 올바르지 않습니다.', false,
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
  if (!membershipId || !input || Object.keys(input).some((key) => key !== 'reason')
    || !reason || reason.length > 500) {
    return managerError(422, 'invalid_member_end', '종료 대상과 이유를 확인해 주세요.', false,
      '구성원 명부에서 대상을 선택하고 종료 이유를 입력해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerJson({
    ...context,
    path: `/v1/control/members/${membershipId}/end`,
    requestSignal: request.signal,
    body: { reason },
  });
}
