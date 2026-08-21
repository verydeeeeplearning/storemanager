import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 메뉴 원가 직접 입력 (PLAN_54 C2 Phase 4).
 *
 * 🔴 **마진 화면의 빈 상태가 권하던 길**이 여기서 열린다. 그 화면은 오래
 *    *"POS 연동 또는 직접 입력"* 이라 말했는데 직접 입력하는 경로가 제품에 없었다 —
 *    production 코드에서 `menu_costs` 에 INSERT 하는 곳이 **0곳**이었다.
 *
 * 🔒 `source` 를 받지 않는다. 서버가 `user_input` 으로 못박는다 — 브라우저가 고를 수
 *    있으면 수기 입력이 POS 인 척할 수 있고, 그러면 자료 충실도가 부푼다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/finance/menu-costs', 'menu-cost-entry');
}
