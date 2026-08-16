import { managerError, proxyManagerGet } from '@/lib/manager-bff';
import { campaignGetTarget, campaignPostTarget } from '@/lib/manager-catchall-routes';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

/** 경로 해소는 `manager-catchall-routes` 허용목록이 소유한다 (PLAN_49 M6.4). */
type Context = { params: Promise<{ campaignId: string; action: string }> };

export async function GET(request: Request, { params }: Context) {
  const raw = await params;
  const path = campaignGetTarget(raw.campaignId, raw.action);
  if (!path) return managerError(404, 'campaign_route_not_found', '캠페인 관찰 기록을 찾을 수 없습니다.', false, '캠페인에서 다시 선택해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path, requestSignal: request.signal });
}

export async function POST(request: Request, { params }: Context) {
  const raw = await params;
  const target = campaignPostTarget(raw.campaignId, raw.action);
  if (!target) return managerError(404, 'campaign_route_not_found', '지원하지 않는 캠페인 변경입니다.', false, '캠페인에서 다시 선택해 주세요.');
  return proxyFeaturePost(request, target.path, target.kind);
}
