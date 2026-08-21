import { NextResponse } from 'next/server';

import { getVerifiedIdentity } from '@/lib/auth';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { proxyUpstream } from '@/lib/upstream';

/**
 * 정제 요약 **읽기** (PLAN_54 C1 Phase 5 · PLAN_50 Phase 3.3).
 *
 * 🔴 **저장만 있고 읽기가 없었다.** `POST /api/redacted-summaries` 는 2026-08-17 에
 *    생겼는데 짝이 되는 GET 이 없었다. 백엔드에는
 *    `GET /v1/redacted-summaries/{id}` 가 실재한다 — BFF 만 비어 있어서 **점주는
 *    자기 매장 사고에 직원이 뭐라고 썼는지 볼 방법이 없었다.** 화면에 보이는 것은
 *    유형 6종 이름과 심각도뿐이라, *"시설 문제 S2"* 만으로는 누수인지 정전인지
 *    냉장고 고장인지 알 수 없어 결국 전화를 건다.
 *
 * 🔒 **없는 요약은 오류가 아니다.** 백엔드가 200 + `resolved:false` 로 답한다 —
 *    404 로 두면 존재 여부가 상태코드로 새어 나가고(PLAN_50 D-4), 화면은 "읽기 실패"와
 *    "아직 요약이 없음"을 구별하지 못한다. 여기서도 그 계약을 그대로 통과시킨다.
 *
 * ⚠️ 저장소가 없던 시절 에이전트 경로가 만든 **dangling ref** 가 실 데이터에 있다
 *    (`incidents.py:607` 이 `redacted:{dedupe_key}` 를 문자열로 조합했다). 그것들이
 *    바로 `resolved:false` 로 떨어지는 대상이다.
 */
export async function GET(
  _request: Request,
  { params }: { params: Promise<{ summaryId: string }> },
) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const { summaryId } = await params;
  // 🔒 상류 경로에 그대로 들어가는 값이다. 백엔드 패턴(`redacted:` 뒤 480자)보다 좁게
  //    받아 경로 조작을 여기서 끊는다 — 슬래시가 들어오면 다른 엔드포인트가 된다.
  if (!/^[A-Za-z0-9._:-]{1,200}$/.test(summaryId)) {
    return NextResponse.json({ detail: '요청 형식이 올바르지 않습니다.' }, { status: 422 });
  }

  if (shouldServeFixture(await e2eBranch())) {
    // 🔒 갈래 하나로 **두 상태를 다 재현**한다. `resolved:false` 를 재현하지 않으면
    //    "요약 없음"을 그리는 코드가 E2E 에서 한 번도 실행되지 않는다.
    if (summaryId.endsWith('dangling')) {
      return NextResponse.json({ status: 'ok', resolved: false, id: summaryId });
    }
    // 🔒 본문 필드는 `body` 다 — `summary` 가 아니다. 픽스처가 실물과 다른 키를 쓰면
    //    E2E 는 초록인데 프로덕션 첫 요청에서 빈 화면이 된다. 이 레포는 그 모양을
    //    이미 여러 번 겪었다(`feature-views.ts` 의 키 어긋남 다섯 건).
    return NextResponse.json({
      status: 'ok',
      resolved: true,
      id: summaryId,
      storeId: '11111111-1111-1111-1111-111111111111',
      purpose: 'incident_report',
      body: '냉장고 온도가 12도까지 올라 재료를 옮겼습니다.',
      authorRole: 'staff',
      createdAt: '2026-08-21T09:00:00+09:00',
    });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json(
      { detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' },
      { status: 503 },
    );
  }
  return proxyUpstream(
    `${apiUrl.replace(/\/$/, '')}/v1/redacted-summaries/${encodeURIComponent(summaryId)}`,
    { headers: { authorization: `Bearer ${identity.accessToken}` } },
  );
}
