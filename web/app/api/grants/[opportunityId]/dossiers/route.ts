import { grantOpportunityId, managerError } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';

type Context = { params: Promise<{ opportunityId: string }> };

export async function POST(request: Request, { params }: Context) {
  const opportunityId = grantOpportunityId((await params).opportunityId);
  if (!opportunityId) return managerError(400, 'invalid_grant_opportunity_id', '지원사업 식별자가 올바르지 않습니다.', false, '매칭 목록에서 다시 선택해 주세요.');
  return proxyFeaturePost(request, `/v1/grants/${opportunityId}/dossiers`, 'dossier-create');
}
