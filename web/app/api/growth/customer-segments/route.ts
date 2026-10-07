import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 고객 세그먼트 만들기 (PLAN_54 C7 Phase 7 · PLAN_14 Phase 1).
 *
 * 🔴 이 문은 **BFF 조차 없었다.** 발송안은 캠페인 초안을 요구하고, 캠페인 초안은
 *    세그먼트를 요구한다 — 사슬의 첫 칸이 비어 있어서 마지막 칸을 부를 수가 없었다.
 *
 * 목록(GET)은 PLAN_70 Phase 2 에서 제거했다. 화면이 부르지 않았고 백엔드 목록 route 도
 * 함께 지웠다(필요하면 git 이력에서 복원).
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/growth/customer-segments', 'customer-segment');
}
