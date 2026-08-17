import { cookies } from 'next/headers';
import { isE2EMockEnabled } from '@/lib/e2e-mock';
import { verifyE2ESession } from '@/lib/e2e-session';
import { createClient, isServerSupabaseConfigured } from '@/lib/supabase/server';

export type VerifiedIdentity = { actorId: string; tenantId: string; role: string; accessToken?: string };

function parseE2E(value: string | undefined): VerifiedIdentity | null {
  if (!isE2EMockEnabled() || !value) return null;
  // HMAC 검증 — 발급 route(/api/test/session)만 유효 쿠키를 만들 수 있다.
  // E2E_TEST_SECRET 미구성이면 어떤 E2E 쿠키도 신뢰하지 않는다(fail-closed).
  return verifyE2ESession(value, process.env.E2E_TEST_SECRET);
}

/**
 * 테넌트 없이 검증된 세션 — **초대 수락 전용** (`F0` · 2026-08-17).
 *
 * 🔴 **왜 별도 함수인가**: `getVerifiedIdentity` 는 `tenant_id` 가 없으면 `null` 을 준다.
 * 그것이 옳다 — tenant-scope 호출에 테넌트 없는 신원이 흘러들면 안 된다. 그런데 **초대
 * 수락자는 정의상 아직 테넌트가 없다.** 그 문 하나만 완화한다.
 *
 * 🔒 **호출처는 초대 수락 라우트뿐이다.** 백엔드도 정확히 같은 완화를 하고
 * (`invitations.py` 의 user-scope 문) `test_user_scope_call_sites.py` 가 그 자리를 AST 로
 * 붙잡는다. 웹 쪽 짝은 `lib/auth-scope.test.ts` 다 — 새 호출처가 생기면 먼저 깨진다.
 *
 * 🔒 **role·tenant 를 돌려주지 않는다.** 담을 자리를 만들면 그 값이 tenant-scope 경로로
 * 흘러갈 통로가 생긴다. 여기서 나가는 것은 `actorId` 와 전달용 토큰뿐이다.
 */
export type UserScopeSession = { actorId: string; accessToken: string };

export async function getUserScopeSession(): Promise<UserScopeSession | null> {
  const cookieStore = await cookies();
  const e2e = parseE2E(cookieStore.get('storeos_e2e_session')?.value);
  if (e2e?.accessToken) return { actorId: e2e.actorId, accessToken: e2e.accessToken };
  if (!isServerSupabaseConfigured()) return null;
  const supabase = await createClient();
  const { data, error } = await supabase.auth.getClaims();
  if (error || !data?.claims) return null;
  const actorId = String((data.claims as Record<string, unknown>).sub ?? '');
  if (!actorId) return null;
  const { data: sessionData } = await supabase.auth.getSession();
  const accessToken = sessionData.session?.access_token;
  // 🔒 토큰이 없으면 실패다. 없는 채로 넘기면 업스트림이 401 을 주고, 사용자에게는
  //    "초대를 수락할 수 없습니다" 로 보인다 — 원인은 우리 쪽 누락인데.
  return accessToken ? { actorId, accessToken } : null;
}

export async function getVerifiedIdentity(): Promise<VerifiedIdentity | null> {
  const cookieStore = await cookies();
  const e2e = parseE2E(cookieStore.get('storeos_e2e_session')?.value);
  if (e2e) return e2e;
  if (!isServerSupabaseConfigured()) return null;
  const supabase = await createClient();
  const { data, error } = await supabase.auth.getClaims();
  if (error || !data?.claims) return null;
  const claims = data.claims as Record<string, unknown>;
  const appMetadata = (claims.app_metadata ?? {}) as Record<string, unknown>;
  const actorId = String(claims.sub ?? '');
  const tenantId = String(appMetadata.tenant_id ?? '');
  const role = String(appMetadata.role ?? '');
  if (!actorId || !tenantId || !role) return null;
  // getSession is used only after getClaims verified identity, solely to forward its access token.
  const { data: sessionData } = await supabase.auth.getSession();
  return { actorId, tenantId, role, accessToken: sessionData.session?.access_token };
}
