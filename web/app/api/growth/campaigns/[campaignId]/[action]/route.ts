import { grantOpportunityId, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ campaignId: string; action: string }> };

export async function GET(request: Request, { params }: Context) {
  const raw = await params;
  const campaignId = grantOpportunityId(raw.campaignId);
  if (!campaignId || raw.action !== 'observations') return managerError(404, 'campaign_route_not_found', '캠페인 관찰 기록을 찾을 수 없습니다.', false, '캠페인에서 다시 선택해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: `/v1/growth/campaigns/${campaignId}/observations`, requestSignal: request.signal });
}

export async function POST(request: Request, { params }: Context) {
  const raw = await params;
  const campaignId = grantOpportunityId(raw.campaignId);
  if (!campaignId || raw.action !== 'manual-result-attestations') return managerError(404, 'campaign_route_not_found', '지원하지 않는 캠페인 변경입니다.', false, '캠페인에서 다시 선택해 주세요.');
  return proxyFeaturePost(request, `/v1/growth/campaigns/${campaignId}/manual-result-attestations`, 'campaign-manual-result');
}
