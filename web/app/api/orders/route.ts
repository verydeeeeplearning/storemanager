import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!storeId) return managerError(400, 'invalid_order_store', '발주 매장이 올바르지 않습니다.', false, '매장을 다시 선택해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: '/v1/ops/order-recommendations', requestSignal: request.signal, query: { storeId } });
}

/**
 * 발주안을 **만드는** 문 (PLAN_54 C8 Phase 6).
 *
 * 🔴 이 문이 없어서 발주안 목록은 영원히 비어 있었다 — 그리고 빈 목록은 *"발주할 것이
 *    없다"* 로 읽힌다. 실제로는 **만들 문이 없었다.** 백엔드
 *    `POST /v1/ops/order-recommendations` 는 처음부터 있었다.
 *
 * 🔒 만드는 것은 **제안**이다. 공급사에 나가는 경로는 이 제품에 없다
 *    (`effect_capability` 는 스키마가 `PROPOSAL_ONLY` 로 못박았다).
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/ops/order-recommendations', 'order-recommendation');
}
