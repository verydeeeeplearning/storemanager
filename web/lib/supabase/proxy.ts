import { createServerClient } from '@supabase/ssr';
import { NextResponse, type NextRequest } from 'next/server';
import { isE2EMockEnabled } from '@/lib/e2e-mock';
import { staffRequestAuthPath, staffRequestReturnTarget } from '@/lib/staff-vacancy';

// 🔴 **초대 경로는 로그아웃 상태를 위한 것이다** (감사 2026-09-03).
//
//    `/invite/` 가 없으면 초대받은 사람이 링크를 열 때 `/login` 으로 튕기고, 그 페이지의
//    `if (!session)` 분기 전체가 도달 불가능한 죽은 코드가 된다. 그 사람은 초대 쿠키 없이
//    로그인하므로 `auth/callback` 이 `plan.kind === 'join'` 을 보지 못하고 **자기 소유
//    TRIAL 테넌트를 만든다.** 곧이어 수락이 `409 already_in_another_tenant` 로 막히는데
//    `users.tenant_id` 는 NOT NULL 단일 값이라 옮길 수도 없다.
//
// ⚠️ 즉 그 되돌릴 수 없는 실패를 막으려고 쓴 코드가, 이 목록 한 줄이 없어서 **항상**
//    그 실패를 일으켰다. 증상이 원인을 닮지 않는 자리다 — 사용자에게는 로그인 화면만
//    보이고, 손상은 그다음 화면에서 드러난다.
//
// 🔒 공개해도 되는 이유는 두 경로가 **스스로 토큰 모양을 검증**하기 때문이다
//    (`api/invitations/start/route.ts` 의 `isInviteToken`, `invite/[token]/page.tsx`).
//    검증 없는 경로를 여기 넣으면 인증을 통째로 우회시키는 것이 된다.
const PUBLIC_PREFIXES = [
  '/login',
  '/auth/',
  '/api/test/',
  '/_next/',
  '/manifest.webmanifest',
  '/invite/',
];

// 🔒 접두사가 아니라 **정확히 그 경로**만 연다. `PUBLIC_PREFIXES` 에 넣으면
//    `/api/invitations/start/…` 같은 하위 경로까지 함께 열린다.
const PUBLIC_EXACT_PATHS = ['/api/invitations/start'];

/**
 * 인증 이전의 판단 하나. **순수 함수로 떼어 둔 것이 요점이다.**
 *
 * 🔴 이 결정이 `updateSession` 안에 묻혀 있는 동안, 그것을 검사하려면 Supabase 클라이언트와
 *    쿠키와 요청 객체가 필요했다. 그래서 아무도 검사하지 않았고 `/invite/` 누락이 웹 테스트
 *    2,153건을 통과했다. 떼어 내면 대역 없이 잴 수 있다.
 */
export function isPublicPath(path: string): boolean {
  if (PUBLIC_PREFIXES.some((prefix) => path === prefix || path.startsWith(prefix))) return true;
  return PUBLIC_EXACT_PATHS.includes(path);
}

export async function updateSession(request: NextRequest) {
  let response = NextResponse.next({ request });
  const path = request.nextUrl.pathname;
  if (isPublicPath(path)) return response;
  // API fetch는 redirect 대신 401 JSON — redirect를 따라간 클라이언트가 로그인 HTML(200)을
  // 빈 객체로 삼켜 세션 만료 원인이 사라지는 문제 방지. 실제 identity 검증은 각 route의
  // getVerifiedIdentity가 수행한다(E2E 쿠키는 HMAC 검증 — lib/e2e-session.ts).
  const isApi = path.startsWith('/api/');
  const candidateTarget = staffRequestReturnTarget(path);
  const returnTarget = candidateTarget.kind === 'valid'
    ? candidateTarget : staffRequestReturnTarget(undefined);
  if (isE2EMockEnabled() && request.cookies.has('storeos_e2e_session')) return response;

  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) {
    if (isApi) return NextResponse.json({ detail: '인증이 구성되지 않았습니다.' }, { status: 401 });
    return NextResponse.redirect(new URL(staffRequestAuthPath('/login', returnTarget, 'auth_not_configured'), request.url));
  }
  const supabase = createServerClient(url, key, {
    cookies: {
      getAll: () => request.cookies.getAll(),
      setAll: (items) => {
        items.forEach(({ name, value }) => request.cookies.set(name, value));
        response = NextResponse.next({ request });
        items.forEach(({ name, value, options }) => response.cookies.set(name, value, options));
      },
    },
  });
  const { data, error } = await supabase.auth.getClaims();
  if (error || !data?.claims) {
    if (isApi) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
    return NextResponse.redirect(new URL(staffRequestAuthPath('/login', returnTarget), request.url));
  }
  return response;
}
