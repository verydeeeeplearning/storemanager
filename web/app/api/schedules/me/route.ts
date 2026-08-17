import { NextResponse } from 'next/server';

import { getVerifiedIdentity } from '@/lib/auth';
import { proxyUpstream } from '@/lib/upstream';

/**
 * `F3` 직원 근무표 BFF.
 *
 * 🔒 **`staffId` 를 보내지 않는다.** 백엔드가 `identity.actor_id` 로 정한다 — 브라우저가
 *    정할 수 있으면 남의 근무표를 읽을 수 있다. 보내도 무시되지만, 보내는 코드가 있으면
 *    다른 화면에 재사용될 때 그 길로 샌다.
 *
 * 🔒 **파라미터는 snake 다** (`store_id`·`date_from`·`date_to`). 같은 `schedules` 라우터
 *    안이라 기존 5종과 같은 표기다 — `SPEC_화면_배선` §5.1 의 함정이 정확히 이 자리다.
 */

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const DATE = /^\d{4}-\d{2}-\d{2}$/;

export async function GET(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const params = new URL(request.url).searchParams;
  const storeId = params.get('storeId') ?? '';
  const from = params.get('dateFrom') ?? '';
  const to = params.get('dateTo') ?? '';
  if (!UUID.test(storeId) || !DATE.test(from) || !DATE.test(to)) {
    return NextResponse.json({ detail: '조회 조건이 올바르지 않습니다.' }, { status: 422 });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json(
      { detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' },
      { status: 503 },
    );
  }
  const query = new URLSearchParams({ store_id: storeId, date_from: from, date_to: to });
  return proxyUpstream(`${apiUrl.replace(/\/$/, '')}/v1/schedules/me?${query}`, {
    headers: { authorization: `Bearer ${identity.accessToken}` },
  });
}
