import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 마진 **관찰 기록** (PLAN_54 C2 Phase 6).
 *
 * 🔴 상류 엔드포인트는 완성돼 있었는데 **부르는 production 코드가 0곳**이었다. 스냅샷
 *    표(`margin_snapshots`)도, 그 위에 서는 알림함 카드도 운영에서는 영원히 비어 있었다.
 *    이 라우트가 그 문을 여는 유일한 production 경로다.
 *
 * 🔒 **읽기(구 `/api/finance/margins` — 2026-10-07 PLAN_70 GS-3 에서 삭제)와 분리된 별도 문이었다.** 조회가 기록을 만들면
 *    화면을 여는 것만으로 알림함에 카드가 쌓이고, 점주는 자기가 만들지 않은 사건을 본다.
 *    마이그레이션 `0066` 주석도 같은 것을 못박는다 — 기록은 명시적 관찰 경계(R2/A0)뿐이다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/finance/margin-observations', 'margin-observation');
}
