import { createHmac, timingSafeEqual } from 'node:crypto';

export type E2ESessionPayload = { actorId: string; tenantId: string; role: string; accessToken?: string };

function hmac(data: string, secret: string) {
  return createHmac('sha256', secret).update(data).digest('base64url');
}

// E2E 세션 쿠키는 `<base64url(json)>.<hmac>` 형태로 서명한다. 발급(/api/test/session)과
// 소비(parseE2E)가 같은 E2E_TEST_SECRET을 쓰므로, mock 게이트가 열린 인스턴스라도
// 시크릿 없이 만든 위조 쿠키는 신뢰되지 않는다(fail-closed).
export function signE2ESession(payload: E2ESessionPayload, secret: string): string {
  const body = Buffer.from(JSON.stringify(payload)).toString('base64url');
  return `${body}.${hmac(body, secret)}`;
}

export function verifyE2ESession(value: string, secret: string | undefined): E2ESessionPayload | null {
  if (!secret) return null;
  const dot = value.lastIndexOf('.');
  if (dot <= 0) return null;
  const body = value.slice(0, dot);
  const signature = Buffer.from(value.slice(dot + 1));
  const expected = Buffer.from(hmac(body, secret));
  if (signature.length !== expected.length || !timingSafeEqual(signature, expected)) return null;
  try {
    const parsed = JSON.parse(Buffer.from(body, 'base64url').toString('utf8')) as E2ESessionPayload;
    return parsed.actorId && parsed.tenantId && parsed.role ? parsed : null;
  } catch {
    return null;
  }
}
