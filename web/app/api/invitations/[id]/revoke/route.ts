import { NextResponse } from 'next/server';

import { getVerifiedIdentity } from '@/lib/auth';
import { proxyUpstream } from '@/lib/upstream';

/**
 * `F0` 초대 취소 BFF.
 *
 * 🔒 **취소는 삭제가 아니다.** 백엔드는 `status='revoked'` 로 바꿀 뿐이고, **이미 수락된
 *    초대는 취소되지 않는다**(409). 취소로 멤버십이 사라지지 않으므로 "취소했으니 못
 *    들어온다" 는 거짓 안심을 만들지 않기 위해서다 — 직원을 내보내는 것은 별개 작업이다.
 *
 * 🔒 **경로 조각을 재조립하지 않는다.** UUID 를 정규식으로 확인하고 `encodeURIComponent`
 *    로 감싼다(`PLAN_49` M6.4 가 고친 경로주입 패턴).
 */

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export async function POST(_request: Request, context: { params: Promise<{ id: string }> }) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const { id } = await context.params;
  if (!UUID.test(id)) {
    return NextResponse.json({ detail: '초대를 찾을 수 없습니다.' }, { status: 422 });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json(
      { detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' },
      { status: 503 },
    );
  }
  return proxyUpstream(
    `${apiUrl.replace(/\/$/, '')}/v1/invitations/${encodeURIComponent(id)}/revoke`,
    { method: 'POST', headers: { authorization: `Bearer ${identity.accessToken}` } },
  );
}
