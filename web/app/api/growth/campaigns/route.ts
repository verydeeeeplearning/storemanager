import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 캠페인 **초안** 만들기 (PLAN_54 C7 Phase 7).
 *
 * 🔴 목록(GET)만 있었다. 백엔드 `POST /v1/growth/campaigns` 는 처음부터 있었는데
 *    BFF 가 비어 있어서, 목록은 언제나 비어 있고 발송안은 만들 수가 없었다.
 * 🔒 매장은 **본문**에 실린다(`CampaignBody.storeId`) — 질의가 아니다.
 *
 * 목록(GET)은 PLAN_70 Phase 2 에서 제거했다. 화면이 부르지 않았고 백엔드 목록 route 도
 * 함께 지웠다(필요하면 git 이력에서 복원).
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/growth/campaigns', 'campaign-draft');
}
