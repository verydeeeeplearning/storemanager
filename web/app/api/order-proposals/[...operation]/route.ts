import { managerError, proxyManagerGet } from '@/lib/manager-bff';
import { orderProposalGetTarget, orderProposalPostTarget } from '@/lib/manager-catchall-routes';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ operation: string[] }> };

export async function GET(request: Request, { params }: Context) {
  const path = orderProposalGetTarget((await params).operation);
  if (!path) return managerError(404, 'order_proposal_not_found', '발주안을 찾을 수 없습니다.', false, '발주 추천에서 다시 선택해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path, requestSignal: request.signal });
}

export async function POST(request: Request, { params }: Context) {
  const target = orderProposalPostTarget((await params).operation);
  if (!target) return managerError(404, 'order_proposal_route_not_found', '지원하지 않는 발주안 변경입니다.', false, '발주안에서 다시 선택해 주세요.');
  return proxyFeaturePost(request, target.path, target.kind);
}
