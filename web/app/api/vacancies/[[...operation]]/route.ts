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
    if (!query) return managerError(400, 'invalid_vacancy_query', '대체근무 조회 범위가 올바르지 않습니다.', false, '매장과 42일 이내 기간을 다시 선택해 주세요.');
    return proxyManagerGet({ ...context, path: '/v1/vacancies', requestSignal: request.signal, query });
  }
  const vacancyId = parts.length === 1 ? managerCaseId(parts[0]) : null;
  if (!vacancyId) return managerError(404, 'vacancy_route_not_found', '지원하지 않는 대체근무 조회입니다.', false, '목록에서 다시 선택해 주세요.');
  return proxyManagerGet({ ...context, path: `/v1/vacancies/${vacancyId}`, requestSignal: request.signal });
}

export async function POST(request: Request, { params }: Context) {
  const parts = (await params).operation ?? [];
  if (parts.length === 1 && parts[0] === 'detect') {
    return proxyFeaturePost(request, '/v1/vacancies/detect', 'vacancy-detect');
  }
  return managerError(404, 'vacancy_route_not_found', '지원하지 않는 대체근무 변경입니다.', false, '대체근무 목록에서 다시 선택해 주세요.');
}
