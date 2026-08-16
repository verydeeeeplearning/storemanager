import { NextResponse, type NextRequest } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { decideBootstrap, FIRST_RUN_LANDING } from '@/lib/onboarding-bootstrap';
import { createClient, isServerSupabaseConfigured } from '@/lib/supabase/server';

/**
 * OAuth 콜백 (PLAN_49 M1.4 · `31` §1 · `23` §2.1·[L3]).
 *
 * 코드 → 세션 교환 → **Provisional Workspace 생성** → **토큰 갱신** → 첫 화면.
 *
 * 🔒 **토큰 갱신을 여기서 한다.** 서버가 방금 `app_metadata.tenant` 를 적었지만 방금 받은
 *    세션 토큰에는 그것이 없다. 갱신하지 않고 앱으로 보내면 모든 tenant-scope 호출이
 *    401 이고, 사용자에게는 "로그인 실패"로 보인다(`23` [L3]).
 *
 * 🔒 **프로비저닝 실패면 앱으로 들여보내지 않는다.** 테넌트 없는 사용자는 빈 앱이 아니라
 *    **고장난 앱**을 본다.
 */

export async function GET(request: NextRequest) {
  const code = request.nextUrl.searchParams.get('code');
  const oauthError = request.nextUrl.searchParams.get('error');
  if (oauthError) {
    return NextResponse.redirect(new URL('/login?reason=oauth_denied', request.url));
  }
  if (!isServerSupabaseConfigured() || !code) {
    return NextResponse.redirect(new URL('/login?reason=invalid_link', request.url));
  }

  const supabase = await createClient();
  const { data, error } = await supabase.auth.exchangeCodeForSession(code);
  if (error || !data.session) {
    return NextResponse.redirect(new URL('/login?reason=expired', request.url));
  }

  const outcome = await provision(data.session.access_token);
  if (outcome.kind === 'failed') {
    return NextResponse.redirect(new URL(outcome.landing, request.url));
  }
  if (outcome.requiresTokenRefresh) {
    // 갱신 실패도 통과시키지 않는다 — 갱신 못 한 토큰으로는 아무 화면도 못 연다.
    const refreshed = await supabase.auth.refreshSession();
    if (refreshed.error) {
      return NextResponse.redirect(new URL('/login?reason=token_refresh_failed', request.url));
    }
  }
  return NextResponse.redirect(new URL(outcome.landing, request.url));
}

async function provision(accessToken: string) {
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl) return decideBootstrap(503, null);
  try {
    const response = await fetch(
      `${apiUrl.replace(/\/$/, '')}/v1/onboarding/workspaces/provisional`,
      {
        method: 'POST',
        headers: { authorization: `Bearer ${accessToken}` },
        cache: 'no-store',
        signal: AbortSignal.timeout(10_000),
      },
    );
    return decideBootstrap(response.status, await response.json().catch(() => null));
  } catch {
    return decideBootstrap(503, null);
  }
}

/** 이미 로그인된 사용자가 콜백을 다시 열면 첫 화면으로 보낸다(멱등). */
export async function POST(request: NextRequest) {
  const identity = await getVerifiedIdentity();
  const landing = identity ? FIRST_RUN_LANDING : '/login';
  return NextResponse.redirect(new URL(landing, request.url), { status: 303 });
}
