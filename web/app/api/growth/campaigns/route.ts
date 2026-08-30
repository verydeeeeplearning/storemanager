import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!storeId) {
    return managerError(
      400,
      'invalid_campaign_store',
      '캠페인 매장이 올바르지 않습니다.',
      false,
      '매장을 다시 선택해 주세요.',
    );
  }
  return proxyManagerGet({
    ...context,
    path: '/v1/growth/campaigns',
    requestSignal: request.signal,
    query: { storeId },
  });
}

/**
 * 캠페인 **초안** 만들기 (PLAN_54 C7 Phase 7).
 *
 * 🔴 목록(GET)만 있었다. 백엔드 `POST /v1/growth/campaigns` 는 처음부터 있었는데
 *    BFF 가 비어 있어서, 목록은 언제나 비어 있고 발송안은 만들 수가 없었다.
 * 🔒 매장은 **본문**에 실린다(`CampaignBody.storeId`) — 질의가 아니다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/growth/campaigns', 'campaign-draft');
}
