import { managerCaseId, managerError, proxyManagerGet, storeRangeQuery } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ operation?: string[] }> };

export async function GET(request: Request, { params }: Context) {
  const parts = (await params).operation ?? [];
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  if (parts.length === 0) {
    const query = storeRangeQuery(new URL(request.url).searchParams);
    if (!query) return managerError(400, 'invalid_schedule_query', '근무표 조회 범위가 올바르지 않습니다.', false, '매장과 42일 이내 기간을 다시 선택해 주세요.');
    return proxyManagerGet({ ...context, path: '/v1/schedules', requestSignal: request.signal, query });
  }
  const id = parts.length === 2 ? managerCaseId(parts[1]) : null;
  const resource = parts[0] === 'cycles' ? 'cycles' : parts[0] === 'drafts' ? 'drafts' : null;
  if (!id || !resource) return managerError(404, 'schedule_route_not_found', '지원하지 않는 근무표 조회입니다.', false, '근무표 목록에서 다시 선택해 주세요.');
  return proxyManagerGet({ ...context, path: `/v1/schedules/${resource}/${id}`, requestSignal: request.signal });
}

export async function POST(request: Request, { params }: Context) {
  const parts = (await params).operation ?? [];
  if (parts.length === 1 && parts[0] === 'cycles') {
    return proxyFeaturePost(request, '/v1/schedules/cycles', 'schedule-cycle');
  }
  const cycleId = parts.length === 3 && parts[0] === 'cycles' && parts[2] === 'drafts'
    ? managerCaseId(parts[1]) : null;
  if (cycleId) return proxyFeaturePost(request, `/v1/schedules/cycles/${cycleId}/drafts`, 'schedule-draft');
  return managerError(404, 'schedule_route_not_found', '지원하지 않는 근무표 변경입니다.', false, '근무표에서 다시 선택해 주세요.');
}
