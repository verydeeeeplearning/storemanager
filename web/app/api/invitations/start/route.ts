import { NextResponse } from 'next/server';

import { INVITE_COOKIE, INVITE_COOKIE_MAX_AGE, isInviteToken } from '@/lib/invite-flow';

/**
 * 초대 합류 시작 — **갈래 쿠키를 심고** 로그인으로 보낸다 (`F0`).
 *
 * ## 🔴 왜 라우트 핸들러인가
 *
 * 처음에는 `/invite/[token]` **페이지 렌더 중에** `cookies().set()` 을 했다. Next 는
 * 서버 컴포넌트 렌더에서 쿠키 변경을 허용하지 않으므로 **런타임에 터진다** — `next build`
 * 도 `tsc` 도 잡지 못한다. 쿠키를 쓸 수 있는 곳은 Server Action 과 라우트 핸들러뿐이다.
 *
 * ## 🔒 왜 POST 인가
 *
 * GET 이면 남의 사이트에서 `<img src="/api/invitations/start?token=공격자토큰">` 하나로
 * **피해자 브라우저에 공격자의 초대 토큰을 심을 수 있다.** 그러면 그 사람의 다음 로그인이
 * 공격자 매장으로 합류를 시도하고, 최소한 자기 워크스페이스 생성이 조용히 건너뛰어진다.
 * `/auth/signout` 을 POST 로 둔 것과 **같은 이유의 같은 선택**이다.
 */
export async function POST(request: Request) {
  const form = await request.formData().catch(() => null);
  const token = form?.get('token');

  // 🔒 유효한 토큰 모양이 아니면 **아무것도 심지 않는다.** 쓰레기 쿠키가 남으면 콜백이
  //    프로비저닝을 건너뛰고, 그 계정은 테넌트 없이 앱에 들어가 모든 화면에서 401 을 본다.
  if (typeof token !== 'string' || !isInviteToken(token)) {
    return NextResponse.redirect(new URL('/login?reason=invalid_invite', request.url), 303);
  }

  // 303 이다 — POST 이후의 리다이렉트는 GET 으로 이어져야 한다.
  const response = NextResponse.redirect(new URL('/login', request.url), 303);
  response.cookies.set(INVITE_COOKIE, token, {
    httpOnly: true,
    sameSite: 'lax',
    path: '/',
    maxAge: INVITE_COOKIE_MAX_AGE,
    secure: process.env.NODE_ENV === 'production',
  });
  return response;
}
