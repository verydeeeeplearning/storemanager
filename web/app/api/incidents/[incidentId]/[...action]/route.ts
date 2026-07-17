import { managerCaseId, managerError, managerPathToken, managerStoreId } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';

type Context = { params: Promise<{ incidentId: string; action: string[] }> };

export async function POST(request: Request, { params }: Context) {
  const raw = await params;
  const incidentId = managerCaseId(raw.incidentId);
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!incidentId || !storeId) return managerError(400, 'invalid_incident_mutation', '사고 변경 범위가 올바르지 않습니다.', false, '사고와 매장을 다시 선택해 주세요.');
  const action = raw.action.join('/');
  const kinds = {
    facts: 'incident-fact', acknowledge: 'incident-acknowledge',
    'take-over': 'incident-takeover', 'manual-attestations': 'incident-closure', reopen: 'incident-reopen',
  } as const;
  if (Object.hasOwn(kinds, action)) {
    return proxyFeaturePost(request, `/v1/incidents/${incidentId}/${action}`, kinds[action as keyof typeof kinds], { storeId });
  }
  if (raw.action.length === 3 && raw.action[0] === 'steps' && raw.action[2] === 'complete') {
    const step = managerPathToken(raw.action[1], 100);
    if (step) return proxyFeaturePost(request, `/v1/incidents/${incidentId}/steps/${step}/complete`, 'incident-step', { storeId });
  }
  return managerError(404, 'incident_route_not_found', '지원하지 않는 사고 변경입니다.', false, '사고 상세에서 다시 선택해 주세요.');
}
