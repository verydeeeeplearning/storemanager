import {
  grantOpportunityId,
  managerError,
  proxyManagerGet,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ campaignId: string }> };

export async function GET(request: Request, { params }: Context) {
  const campaignId = grantOpportunityId((await params).campaignId);
  if (!campaignId) {
    return managerError(
      400,
      'invalid_campaign_id',
      '캠페인 식별자가 올바르지 않습니다.',
      false,
      '캠페인 목록에서 다시 선택해 주세요.',
    );
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: `/v1/growth/campaigns/${campaignId}/dispatch-preview`,
    requestSignal: request.signal,
  });
}
