import { NextResponse } from 'next/server';
import { isUuid } from '@/lib/bff-input';
import { proxyFeaturePostAt } from '@/lib/manager-feature-route';

/**
 * 승급 결정 — 맡긴다 / 아직 아니다 (`PLAN_61` P8.4).
 *
 * 🔴 **지금은 승인이 `autonomy_state` 의 레벨을 올려 기록할 뿐 판단에 닿지 않는다**
 *    (2026-10-08 PLAN_70 D-42). 그 레벨을 읽는 코드가 없고, 판정의 자율도는 `PolicySnapshot` 에
 *    필드가 없어 언제나 기본값 `L3` 이다. 종전 서술은 "그 레벨이 `L3` 을 넘으면 사람 확인이
 *    빠진다" 였는데 승인과 판정이 이어져 있지 않으므로 사실이 아니었다. 화면은 이 사실을
 *    `RECORD_ONLY_NOTE` 로 함께 말한다. 읽는 쪽이 생기면(PLAN_70 Phase 5 설계) 이 주석도 고친다.
 *
 * 🔒 `proposalId` 를 **UUID 로 요구한다.** 존재만 보면 임의 문자열이 업스트림 경로로 가고,
 *    백엔드는 `UUID` 파싱 실패를 422 로 돌려주는데 그것은 화면에서 권한 거부와 구별되지
 *    않는다([[4xx-without-reaching-authz]]).
 */
export async function POST(
  request: Request,
  { params }: { params: Promise<{ proposalId: string }> },
) {
  const { proposalId } = await params;
  if (!isUuid(proposalId)) {
    return NextResponse.json({ detail: '알 수 없는 요청입니다.' }, { status: 404 });
  }
  return proxyFeaturePostAt({
    request,
    path: `/v1/evals/promotions/${proposalId}/decision`,
    kind: 'promotion-decision',
  });
}
