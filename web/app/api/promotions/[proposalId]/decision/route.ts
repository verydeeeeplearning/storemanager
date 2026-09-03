import { NextResponse } from 'next/server';
import { isUuid } from '@/lib/bff-input';
import { proxyFeaturePostAt } from '@/lib/manager-feature-route';

/**
 * 승급 결정 — 맡긴다 / 아직 아니다 (`PLAN_61` P8.4).
 *
 * 🔴 **이것은 저장이 아니라 권한 위임이다.** 승인 하나가 `autonomy_state` 의 레벨을 올리고,
 *    그 레벨이 `L3` 을 넘으면 그 업무의 판단에서 **사람 확인이 빠진다**
 *    (`judge_against_standard._MIN_AUTONOMY`). 확인 카드의 ✓ 가 M2 를 발급하는 것과 같은
 *    무게다 — 그래서 되돌릴 수 있다는 사실을 화면이 함께 말한다.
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
