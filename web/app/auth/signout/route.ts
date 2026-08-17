import { cookies } from 'next/headers';
import { NextResponse } from 'next/server';

import { isServerSupabaseConfigured, createClient } from '@/lib/supabase/server';

/**
 * 로그아웃 — `F3c` 내 계정에서 쓴다.
 *
 * 🔒 **POST 전용이다.** GET 링크로 만들면 다른 사이트의 `<img src="…/auth/signout">` 하나로
 *    사용자가 로그아웃된다. 위험하진 않아도 사용자가 이유를 모른 채 튕겨 나가고, 그건
 *    "앱이 자꾸 로그아웃돼요" 라는 재현 불가 버그로 돌아온다.
 *
 * 🔒 **E2E 세션 쿠키도 함께 지운다.** Supabase 쿠키만 지우면 `E2E_MOCK` 환경에서
 *    `getVerifiedIdentity()` 가 E2E 쿠키로 계속 통과해 **로그아웃이 아무 일도 하지 않는다** —
 *    그러면서 화면은 로그인 화면으로 갔다가 다시 튕겨 들어온다.
 */
export async function POST(request: Request) {
  if (isServerSupabaseConfigured()) {
    const supabase = await createClient();
    await supabase.auth.signOut();
  }
  (await cookies()).delete('storeos_e2e_session');
  return NextResponse.redirect(new URL('/login', request.url), { status: 303 });
}
