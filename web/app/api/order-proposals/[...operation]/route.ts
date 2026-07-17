import { managerCaseId, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ operation: string[] }> };

export async function GET(request: Request, { params }: Context) {
  const parts = (await params).operation;
  const proposalId = parts.length === 1 ? managerCaseId(parts[0]) : null;
  if (!proposalId) return managerError(404, 'order_proposal_not_found', '발주안을 찾을 수 없습니다.', false, '발주 추천에서 다시 선택해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: `/v1/order-proposals/${proposalId}`, requestSignal: request.signal });
}

export async function POST(request: Request, { params }: Context) {
  const parts = (await params).operation;
  const proposalId = parts.length === 2 ? managerCaseId(parts[0]) : null;
  const kinds = {
    versions: 'order-version', export: 'order-export',
    'manual-order-attestations': 'order-manual-attestation', 'arrival-events': 'order-arrival',
  } as const;
  const action = parts[1];
  const kind = action && Object.hasOwn(kinds, action) ? kinds[action as keyof typeof kinds] : null;
  if (!proposalId || !kind) return managerError(404, 'order_proposal_route_not_found', '지원하지 않는 발주안 변경입니다.', false, '발주안에서 다시 선택해 주세요.');
  return proxyFeaturePost(request, `/v1/order-proposals/${proposalId}/${action}`, kind);
}
