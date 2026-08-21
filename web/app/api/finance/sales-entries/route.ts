import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 판매량 직접 입력 (PLAN_54 C2 Phase 4).
 *
 * 🔒 **멱등키를 필수로 받는다.** 두 번 눌러 매출이 두 배가 되면 그 화면의 숫자는
 *    전부 못 믿는 값이 된다. 재제출은 200(기존 것), 새로 만들면 201, 같은 키에
 *    **다른 사실**이 오면 409 다 — 조용히 덮으면 앞의 입력이 흔적 없이 사라진다.
 *
 * 🔒 금액을 받지 않는다. 마진은 `설정된 판매가 × 수량` 이다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/finance/sales-entries', 'sales-entry');
}
