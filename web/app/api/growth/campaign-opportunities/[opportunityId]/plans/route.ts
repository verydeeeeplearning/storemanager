import { grantOpportunityId, managerError } from '@/lib/manager-bff';
import { CAMPAIGN_PLAN_ERROR_DETAILS } from '@/lib/campaign-plan';
import { proxyFeaturePost } from '@/lib/manager-feature-route';

type Context = { params: Promise<{ opportunityId: string }> };

export async function POST(request: Request, { params }: Context) {
  const opportunityId = grantOpportunityId((await params).opportunityId);
  if (!opportunityId) return managerError(400, 'invalid_campaign_opportunity_id', '캠페인 기회 식별자가 올바르지 않습니다.', false, '기회 목록에서 다시 선택해 주세요.');
  // 단위가 섞인 재고의 이유 코드(확인 필요, 구성 변경)만 화면까지 전한다.
  return proxyFeaturePost(
    request,
    `/v1/growth/campaign-opportunities/${opportunityId}/plans`,
    'campaign-plan',
    undefined,
    undefined,
    CAMPAIGN_PLAN_ERROR_DETAILS,
  );
}
