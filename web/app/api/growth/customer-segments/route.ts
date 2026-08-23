import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

/**
 * 고객 세그먼트 (PLAN_54 C7 Phase 7 · PLAN_14 Phase 1).
 *
 * 🔴 이 문은 **BFF 조차 없었다.** 발송안은 캠페인 초안을 요구하고, 캠페인 초안은
 *    세그먼트를 요구한다 — 사슬의 첫 칸이 비어 있어서 마지막 칸을 부를 수가 없었다.
 */
export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!storeId) {
    return managerError(400, 'invalid_segment_store', '세그먼트 매장이 올바르지 않습니다.', false, '매장을 다시 선택해 주세요.');
  }
  return proxyManagerGet({
    ...context,
    path: '/v1/growth/customer-segments',
    requestSignal: request.signal,
    query: { storeId },
  });
}

export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/growth/customer-segments', 'customer-segment');
}
