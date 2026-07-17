import { e2eLaborFixture } from '@/lib/labor-e2e';
import { managerCaseId, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ operation?: string[] }> };

export async function GET(request: Request, { params }: Context) {
  const parts = (await params).operation ?? [];
  const correctionId = parts.length === 1 ? managerCaseId(parts[0]) : null;
  if (!correctionId) return managerError(404, 'correction_route_not_found', '근태 정정 요청을 찾을 수 없습니다.', false, '예외 목록에서 다시 선택해 주세요.');
  // E2E fixture는 자체 인증 게이트를 가진다 — upstream 구성 없이 동작해야 하므로 context보다 앞.
  const fixture = await e2eLaborFixture('correction');
  if (fixture) return fixture;
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: `/v1/attendance/corrections/${correctionId}`, requestSignal: request.signal });
}

export async function POST(request: Request, { params }: Context) {
  const parts = (await params).operation ?? [];
  if (parts.length === 0) return proxyFeaturePost(request, '/v1/attendance/corrections', 'attendance-correction');
  const correctionId = parts.length === 2 ? managerCaseId(parts[0]) : null;
  const action = parts[1];
  const kinds = {
    decision: 'attendance-decision',
    dispute: 'attendance-dispute',
    withdraw: 'attendance-withdraw',
  } as const;
  const kind = action && Object.hasOwn(kinds, action) ? kinds[action as keyof typeof kinds] : null;
  if (!correctionId || !kind) return managerError(404, 'correction_route_not_found', '지원하지 않는 근태 정정 변경입니다.', false, '정정 요청에서 다시 선택해 주세요.');
  return proxyFeaturePost(
    request,
    `/v1/attendance/corrections/${correctionId}/${action}`,
    kind,
    undefined,
    action === 'decision' ? () => e2eLaborFixture('decision') : undefined,
  );
}
