import { NextResponse } from 'next/server';

import { getUserScopeSession } from '@/lib/auth';
import { INVITE_COOKIE, isInviteToken } from '@/lib/invite-flow';
import { proxyUpstream } from '@/lib/upstream';

/**
 * `F0` 초대 **수락** BFF — 웹에서 user-scope 를 쓰는 **유일한 자리**.
 *
 * 🔴 **왜 `getVerifiedIdentity` 가 아닌가**: 그 함수는 `app_metadata.tenant_id` 가 없으면
 * `null` 을 준다. 초대 수락자는 **정의상 아직 테넌트가 없다** — 그 요구를 그대로 두면
 * 수락이 원리상 불가능하고, 사용자에게는 "로그인이 필요합니다" 로만 보인다(방금 로그인했는데).
 *
 * 백엔드도 정확히 같은 완화를 하고(`invitations.py` user-scope 문) 같은 방어 셋으로 갚는다:
 * 256비트 난수 · 만료 · 단회성.
 *
 * 🔒 **수락에 성공하면 초대 쿠키를 지운다.** 남겨 두면 다음 로그인에서 콜백이 또 합류
 *    중이라고 판단해 프로비저닝을 건너뛰고, 그 계정은 테넌트 없이 앱에 들어간다.
 */

const DATE = /^\d{4}-\d{2}-\d{2}$/;

type AcceptBody = {
  token?: unknown;
  name?: unknown;
  birthDate?: unknown;
  hireDate?: unknown;
  selfConsentRef?: unknown;
};

export async function POST(request: Request) {
  const session = await getUserScopeSession();
  if (!session) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const body = (await request.json().catch(() => null)) as AcceptBody | null;
  const token = body?.token;
  if (!isInviteToken(token)) {
    return NextResponse.json({ detail: '초대 링크가 올바르지 않습니다.' }, { status: 422 });
  }
  const name = typeof body?.name === 'string' ? body.name.trim().slice(0, 40) : '';
  const birthDate = typeof body?.birthDate === 'string' ? body.birthDate : '';
  const hireDate = typeof body?.hireDate === 'string' ? body.hireDate : '';
  const selfConsentRef =
    typeof body?.selfConsentRef === 'string' ? body.selfConsentRef.trim().slice(0, 200) : '';
  // 점주가 입사일을 확정한 초대에서는 입사일 없이 수락한다. 확정 여부는 서버가 판단한다.
  if (!name || !DATE.test(birthDate) || (hireDate !== '' && !DATE.test(hireDate)) || !selfConsentRef) {
    return NextResponse.json(
      { detail: '이름·생년월일과 동의가 모두 필요합니다.' },
      { status: 422 },
    );
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl) {
    return NextResponse.json({ detail: '운영 API 가 구성되지 않았습니다.' }, { status: 503 });
  }

  const upstream = await proxyUpstream(
    `${apiUrl.replace(/\/$/, '')}/v1/invitations/accept?token=${encodeURIComponent(token)}`,
    {
      method: 'POST',
      headers: {
        authorization: `Bearer ${session.accessToken}`,
        'content-type': 'application/json',
      },
      body: JSON.stringify({
        name,
        birthDate,
        ...(hireDate ? { hireDate } : {}),
        selfConsentRef,
      }),
    },
  );

  if (upstream.status === 200) {
    // 🔒 합류가 끝났으므로 갈래 쿠키를 **반드시** 지운다 — 위 주석 참조.
    upstream.cookies.set(INVITE_COOKIE, '', { path: '/', maxAge: 0, httpOnly: true });
  }
  return upstream;
}
