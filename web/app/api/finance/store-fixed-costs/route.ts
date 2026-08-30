import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 매장 **월 고정비** 입력 (PLAN_56 Phase 3).
 *
 * 🔴 이 한 칸이 없으면 *"얼마를 팔아야 남나"* 에 답할 수 없다. 그리고 **0원으로 대신하지
 *    않는다** — 미신고를 0으로 그리면 손익분기가 0원이 되어 *"이미 흑자"* 라는 거짓이 된다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/finance/store-fixed-costs', 'store-fixed-cost-entry');
}
