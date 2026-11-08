import { managerCaseId, managerError, proxyManagerGet, storeRangeQuery } from '@/lib/manager-bff';
import { proxyFeaturePost, proxyFeaturePostAt } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ operation?: string[] }> };

export async function GET(request: Request, { params }: Context) {
  const parts = (await params).operation ?? [];
  const context = await managerProxyContext(parts.length === 2 && parts[1] === 'coordination'
    ? ['owner', 'hq_admin', 'store_manager'] : undefined);
  if (!context.ok) return context.response;
  if (parts.length === 0) {
    const query = storeRangeQuery(new URL(request.url).searchParams);
    if (!query) return managerError(400, 'invalid_vacancy_query', '대체근무 조회 범위가 올바르지 않습니다.', false, '매장과 42일 이내 기간을 다시 선택해 주세요.');
    return proxyManagerGet({ ...context, path: '/v1/vacancies', requestSignal: request.signal, query });
  }
  if (parts.length === 2 && parts[1] === 'coordination') {
    const vacancyId = managerCaseId(parts[0]);
    if (!vacancyId) return managerError(404, 'vacancy_route_not_found', '지원하지 않는 응답 조회입니다.', false, '업무에서 다시 선택해 주세요.');
    if (new URL(request.url).searchParams.size > 0) return managerError(400, 'invalid_vacancy_coordination_query', '직원 응답은 다른 조회 범위를 지정할 수 없습니다.', false, '업무에서 다시 확인해 주세요.');
    return proxyManagerGet({ ...context, path: `/v1/vacancies/${vacancyId}/coordination`, requestSignal: request.signal });
  }
  if (parts.length === 2 && parts[1] === 'fairness-reviews') {
    const vacancyId = managerCaseId(parts[0]);
    if (!vacancyId) return managerError(404, 'vacancy_route_not_found', '지원하지 않는 검토 조회입니다.', false, '업무에서 다시 선택해 주세요.');
    if (new URL(request.url).searchParams.size > 0) return managerError(400, 'invalid_vacancy_review_query', '검토 요청은 다른 직원이나 조회 범위를 지정할 수 없습니다.', false, '업무에서 다시 확인해 주세요.');
    return proxyManagerGet({ ...context, path: `/v1/vacancies/${vacancyId}/fairness-reviews`, requestSignal: request.signal });
  }
  if (parts.length === 2 && parts[1] === 'me') {
    const vacancyId = managerCaseId(parts[0]);
    if (!vacancyId) return managerError(404, 'vacancy_route_not_found', '지원하지 않는 대체근무 조회입니다.', false, '목록에서 다시 선택해 주세요.');
    if (new URL(request.url).searchParams.size > 0) return managerError(400, 'invalid_vacancy_self_query', '본인 요청은 다른 직원이나 조회 범위를 지정할 수 없습니다.', false, '받은 요청 링크에서 다시 확인해 주세요.');
    return proxyManagerGet({ ...context, path: `/v1/vacancies/${vacancyId}/me`, requestSignal: request.signal });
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
  if (parts.length === 2 && parts[1] === 'fairness-reviews') {
    const vacancyId = managerCaseId(parts[0]);
    if (!vacancyId) return managerError(404, 'vacancy_route_not_found', '지원하지 않는 검토 요청입니다.', false, '업무에서 다시 선택해 주세요.');
    if (new URL(request.url).searchParams.size > 0) return managerError(400, 'invalid_vacancy_review_query', '검토 요청은 다른 직원이나 조회 범위를 지정할 수 없습니다.', false, '업무에서 다시 확인해 주세요.');
    return proxyFeaturePostAt({ request, path: `/v1/vacancies/${vacancyId}/fairness-reviews`, kind: 'vacancy-fairness-review' });
  }
  if (parts.length === 2 && (parts[1] === 'selection-proposals' || parts[1] === 'revision-drafts')) {
    const targetId = managerCaseId(parts[0]);
    if (!targetId) return managerError(404, 'vacancy_route_not_found', '지원하지 않는 대체근무 요청입니다.', false, '업무에서 다시 선택해 주세요.');
    if (new URL(request.url).searchParams.size > 0) return managerError(400, 'invalid_vacancy_query', '요청은 다른 조회 범위를 지정할 수 없습니다.', false, '업무에서 다시 확인해 주세요.');
    // 경로는 글자 그대로 적는다. 변수로 합치면 백엔드 경로 대조 센서가 읽지 못한다.
    if (parts[1] === 'selection-proposals') {
      return proxyFeaturePostAt({
        request, path: `/v1/vacancies/${targetId}/selection-proposals`, kind: 'vacancy-selection',
      });
    }
    return proxyFeaturePostAt({
      request, path: `/v1/vacancies/${targetId}/revision-drafts`, kind: 'vacancy-revision-draft',
    });
  }
  const vacancyId = parts.length === 3 && parts[2] === 'me' ? managerCaseId(parts[0]) : null;
  if (vacancyId && ['responses', 'withdrawals', 'objections'].includes(parts[1])) {
    if (new URL(request.url).searchParams.size > 0) return managerError(400, 'invalid_vacancy_self_query', '본인 요청은 다른 직원이나 조회 범위를 지정할 수 없습니다.', false, '받은 요청 링크에서 다시 확인해 주세요.');
    if (parts[1] === 'responses') return proxyFeaturePostAt({
      request, path: `/v1/vacancies/${vacancyId}/responses/me`, kind: 'vacancy-response',
    });
    if (parts[1] === 'withdrawals') return proxyFeaturePostAt({
      request, path: `/v1/vacancies/${vacancyId}/withdrawals/me`, kind: 'vacancy-withdrawal',
    });
    return proxyFeaturePostAt({
      request, path: `/v1/vacancies/${vacancyId}/objections/me`, kind: 'vacancy-objection',
    });
  }
  return managerError(404, 'vacancy_route_not_found', '지원하지 않는 대체근무 변경입니다.', false, '대체근무 목록에서 다시 선택해 주세요.');
}
