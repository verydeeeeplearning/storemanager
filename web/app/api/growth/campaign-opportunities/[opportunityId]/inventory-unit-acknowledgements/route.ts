import { CAMPAIGN_PLAN_ERROR_DETAILS } from '@/lib/campaign-plan';
import { grantOpportunityId, managerError } from '@/lib/manager-bff';
import { proxyFeaturePostAt } from '@/lib/manager-feature-route';

type Context = { params: Promise<{ opportunityId: string }> };

/**
 * 단위가 섞인 재고를 점주가 확인한다 (P71-F040b).
 *
 * 🔒 본문은 확인할 구성의 지문과 문장 코드뿐이다. 누가 확인하는지는 세션이 정하고, 백엔드가
 *    owner, hq_admin 역할만 받는다. 구성이 이미 바뀌었다는 이유 코드는 화면까지 전한다.
 */
export async function POST(request: Request, { params }: Context) {
  const opportunityId = grantOpportunityId((await params).opportunityId);
  if (!opportunityId) return managerError(400, 'invalid_campaign_opportunity_id', '캠페인 기회 식별자가 올바르지 않습니다.', false, '기회 목록에서 다시 선택해 주세요.');
  return proxyFeaturePostAt({
    request,
    path: `/v1/growth/campaign-opportunities/${opportunityId}/inventory-unit-acknowledgements`,
    kind: 'campaign-inventory-unit-acknowledgement',
    upstreamDetails: CAMPAIGN_PLAN_ERROR_DETAILS,
  });
}
