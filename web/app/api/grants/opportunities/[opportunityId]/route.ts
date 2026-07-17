import {
  grantOpportunityId,
  managerError,
  proxyManagerGet,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ opportunityId: string }> };

export async function GET(request: Request, { params }: Context) {
  const opportunityId = grantOpportunityId((await params).opportunityId);
  if (!opportunityId) {
    return managerError(
      400,
      'invalid_grant_opportunity_id',
      '지원사업 식별자가 올바르지 않습니다.',
      false,
      '추천 목록에서 지원사업을 다시 선택해 주세요.',
    );
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: `/v1/grants/opportunities/${opportunityId}`,
    requestSignal: request.signal,
  });
}
