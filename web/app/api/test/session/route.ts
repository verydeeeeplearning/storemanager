import { timingSafeEqual } from 'node:crypto';
import { NextResponse } from 'next/server';
import { signE2ESession } from '@/lib/e2e-session';

function equal(left: string, right: string) {
  const a = Buffer.from(left); const b = Buffer.from(right);
  return a.length === b.length && timingSafeEqual(a, b);
}

export async function POST(request: Request) {
  if (process.env.NODE_ENV === 'production' || process.env.E2E_MOCK !== '1') return NextResponse.json({ detail: 'not_found' }, { status: 404 });
  const expected = process.env.E2E_TEST_SECRET;
  const body = await request.json() as { email?: string; secret?: string; role?: string };
  if (!expected || !body.secret || !equal(body.secret, expected)) return NextResponse.json({ detail: 'unauthorized' }, { status: 401 });
  // accessToken은 E2E 전용 더미 토큰이다. 이 route 자체가 위(비-production + E2E_MOCK=1 + secret) 가드로만
  // 열리므로 prod에는 절대 노출되지 않으며, 서버측 briefing 로더의 accessToken 가드를 통과시키는 용도다.
  // HMAC 서명 쿠키 — 소비 측(parseE2E)이 같은 시크릿으로 검증하므로 수기 위조 쿠키는 무효.
  const value = signE2ESession({ actorId: body.email ?? 'e2e-user', tenantId: '11111111-1111-1111-1111-111111111111', role: body.role ?? 'owner', accessToken: 'e2e-mock-access-token' }, expected);
  const response = NextResponse.json({ status: 'ok' });
  response.cookies.set('storeos_e2e_session', value, { httpOnly: true, sameSite: 'lax', secure: false, path: '/', maxAge: 3600 });
  return response;
}
