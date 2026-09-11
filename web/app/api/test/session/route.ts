import { timingSafeEqual } from 'node:crypto';
import { NextResponse } from 'next/server';
import { signE2ESession } from '@/lib/e2e-session';

/**
 * E2E 전용 세션 발급.
 *
 * 🔒 **발급할 수 있는 토큰은 허용목록이다** (PLAN_54 C4 Phase 2). 요청 본문이 토큰을
 *    자유롭게 정하게 두면, 게이트가 열린 인스턴스에서 이 라우트가 **임의 토큰을 쿠키에
 *    싣는 장치**가 된다. 아는 네 개(점주·매장 A 직원·매니저·매장 B 직원)만 싣는다 — 넷은
 *    `scripts/dev/run_local_dev_api.py` 가 받는 값과 같아야 하고,
 *    `test/unit/test_live_e2e_harness_contract.py` 가 그 일치를 상시 고정한다.
 */

// `run_local_dev_api.DEV_BEARER_TOKEN` 과 같은 값이어야 한다.
const DEFAULT_ACCESS_TOKEN = 'e2e-mock-access-token';
// `run_local_dev_api.DEV_INVITEE_TOKEN` 과 같은 값이어야 한다.
const INVITEE_ACCESS_TOKEN = 'e2e-mock-invitee-token';
// `run_local_dev_api.DEV_MANAGER_TOKEN` 과 같은 값이어야 한다.
const MANAGER_ACCESS_TOKEN = 'e2e-mock-manager-token';
// run_local_dev_api.DEV_STAFF_B_TOKEN: fixed second-store staff principal.
const STAFF_B_ACCESS_TOKEN = 'e2e-mock-staff-b-token';
const ISSUABLE_TOKENS = new Set([
  DEFAULT_ACCESS_TOKEN,
  INVITEE_ACCESS_TOKEN,
  MANAGER_ACCESS_TOKEN,
  STAFF_B_ACCESS_TOKEN,
]);

function equal(left: string, right: string) {
  const a = Buffer.from(left); const b = Buffer.from(right);
  return a.length === b.length && timingSafeEqual(a, b);
}

export async function POST(request: Request) {
  if (process.env.NODE_ENV === 'production' || process.env.E2E_MOCK !== '1') return NextResponse.json({ detail: 'not_found' }, { status: 404 });
  const expected = process.env.E2E_TEST_SECRET;
  const body = await request.json() as { email?: string; secret?: string; role?: string; accessToken?: string };
  if (!expected || !body.secret || !equal(body.secret, expected)) return NextResponse.json({ detail: 'unauthorized' }, { status: 401 });
  // ⚠️ 모르는 값이면 **거부한다.** 조용히 기본값으로 떨어뜨리면 오타 하나가 "점주로
  //    로그인된 초대받는 사람"을 만들고, 그 세션으로 수락하면 되돌릴 수 없다.
  if (body.accessToken !== undefined && !ISSUABLE_TOKENS.has(body.accessToken)) {
    return NextResponse.json({ detail: 'unknown_access_token' }, { status: 422 });
  }
  // accessToken은 E2E 전용 더미 토큰이다. 이 route 자체가 위(비-production + E2E_MOCK=1 + secret) 가드로만
  // 열리므로 prod에는 절대 노출되지 않으며, 서버측 briefing 로더의 accessToken 가드를 통과시키는 용도다.
  // HMAC 서명 쿠키 — 소비 측(parseE2E)이 같은 시크릿으로 검증하므로 수기 위조 쿠키는 무효.
  const value = signE2ESession({ actorId: body.email ?? 'e2e-user', tenantId: '11111111-1111-1111-1111-111111111111', role: body.role ?? 'owner', accessToken: body.accessToken ?? DEFAULT_ACCESS_TOKEN }, expected);
  const response = NextResponse.json({ status: 'ok' });
  response.cookies.set('storeos_e2e_session', value, { httpOnly: true, sameSite: 'lax', secure: false, path: '/', maxAge: 3600 });
  return response;
}
