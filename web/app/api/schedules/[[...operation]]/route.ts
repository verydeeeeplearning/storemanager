import {
  managerCaseId,
  managerError,
  managerStoreId,
  proxyManagerGet,
  storeRangeQuery,
} from '@/lib/manager-bff';
import { proxyFeaturePost, proxyFeaturePostAt, proxyFeaturePut } from '@/lib/manager-feature-route';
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
  if (parts.length === 2 && parts[0] === 'confirmations' && parts[1] === 'me') {
    const query = storeRangeQuery(new URL(request.url).searchParams);
    if (!query) return managerError(400, 'invalid_schedule_query', '근무표 조회 범위가 올바르지 않습니다.', false, '매장과 기간을 다시 선택해 주세요.');
    return proxyManagerGet({ ...context, path: '/v1/schedules/confirmations/me', requestSignal: request.signal, query });
  }
  // 점주가 저장한 요일별 필요 인원 (P71-F018).
  if (parts.length === 1 && parts[0] === 'staffing-demand') {
    const storeId = managerStoreId(new URL(request.url).searchParams);
    if (!storeId) return managerError(400, 'invalid_schedule_query', '매장을 다시 선택해 주세요.', false, '매장을 선택한 뒤 다시 시도해 주세요.');
    return proxyManagerGet({
      ...context,
      path: '/v1/schedules/staffing-demand',
      requestSignal: request.signal,
      query: { store_id: storeId },
    });
  }
  // 직원 본인의 이견과 답변 (P71-F022).
  if (parts.length === 2 && parts[0] === 'objections' && parts[1] === 'me') {
    const storeId = managerStoreId(new URL(request.url).searchParams);
    if (!storeId) return managerError(400, 'invalid_schedule_query', '매장을 다시 선택해 주세요.', false, '매장을 선택한 뒤 다시 시도해 주세요.');
    return proxyManagerGet({
      ...context,
      path: '/v1/schedules/objections/me',
      requestSignal: request.signal,
      query: { store_id: storeId },
    });
  }
  // 점주가 주기의 이견 목록을 읽는다 (P71-F022).
  const objectionCycleId = parts.length === 3 && parts[0] === 'cycles' && parts[2] === 'objections'
    ? managerCaseId(parts[1]) : null;
  if (objectionCycleId) {
    return proxyManagerGet({
      ...context,
      path: `/v1/schedules/cycles/${objectionCycleId}/objections`,
      requestSignal: request.signal,
    });
  }
  // 점주가 현재 공개된 근무표의 직원 확인 현황을 읽는다 (P71-F022).
  const statusCycleId = parts.length === 3 && parts[0] === 'cycles' && parts[2] === 'acknowledgements'
    ? managerCaseId(parts[1]) : null;
  if (statusCycleId) {
    return proxyManagerGet({
      ...context,
      path: `/v1/schedules/cycles/${statusCycleId}/acknowledgements`,
      requestSignal: request.signal,
    });
  }
  const id = parts.length === 2 ? managerCaseId(parts[1]) : null;
  const resource = parts[0] === 'cycles' ? 'cycles' : null;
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
  if (cycleId) {
    return proxyFeaturePostAt({
      request,
      path: `/v1/schedules/cycles/${cycleId}/drafts`,
      kind: 'schedule-draft',
    });
  }
  // 🔴 확정 승인 요청 (PLAN_54 C6 Phase 5). 초안을 승인 검토함으로 올리는 **유일한**
  //    문인데 웹 소비자가 0건이라, 만든 초안이 어디로도 가지 못했다.
  const draftId = parts.length === 3 && parts[0] === 'drafts' && parts[2] === 'approval-request'
    ? managerCaseId(parts[1]) : null;
  if (draftId) {
    return proxyFeaturePostAt({
      request,
      path: `/v1/schedules/drafts/${draftId}/approval-request`,
      kind: 'schedule-approval-request',
    });
  }
  const objectionConfirmationId = parts.length === 3 && parts[0] === 'confirmations'
    && parts[2] === 'objections' ? managerCaseId(parts[1]) : null;
  if (objectionConfirmationId) {
    return proxyFeaturePostAt({ request,
      path: `/v1/schedules/confirmations/${objectionConfirmationId}/objections`,
      kind: 'schedule-objection' });
  }
  const answeredObjectionId = parts.length === 3 && parts[0] === 'objections'
    && parts[2] === 'response' ? managerCaseId(parts[1]) : null;
  if (answeredObjectionId) {
    return proxyFeaturePostAt({ request,
      path: `/v1/schedules/objections/${answeredObjectionId}/response`,
      kind: 'schedule-objection-response' });
  }
  const confirmationId = parts.length === 4 && parts[0] === 'confirmations'
    && parts[2] === 'acknowledgements' && parts[3] === 'me' ? managerCaseId(parts[1]) : null;
  if (confirmationId) {
    return proxyFeaturePostAt({ request,
      path: `/v1/schedules/confirmations/${confirmationId}/acknowledgements/me`,
      kind: 'schedule-acknowledgement' });
  }
  return managerError(404, 'schedule_route_not_found', '지원하지 않는 근무표 변경입니다.', false, '근무표에서 다시 선택해 주세요.');
}

/**
 * 직원 근무 가능 입력 (PLAN_54 C6 Phase 3).
 *
 * 🔴 이 라우트가 없어서 `PUT /v1/schedules/cycles/{cycle_id}/availability/me` 는 **부를 수
 *    없는 문**이었다. 그 사이 점주의 초안은 `blocking_inputs: "…근무가능 미제출"` 로
 *    막혀 있었다 — 아무도 낼 수 없는 입력을 기다리면서.
 *
 * 🔒 **`me` 는 리터럴이다.** 백엔드가 `identity.actor_id` 로 사람을 정하므로 여기에 다른
 *    값이 오면 그것은 남의 입력을 내려는 시도이고, 상류가 무시한다 해도 **그 요청을
 *    만들 수 있게 두지 않는다** — 다른 화면이 이 경로를 재사용할 때 그 길로 샌다.
 */
export async function PUT(request: Request, { params }: Context) {
  const parts = (await params).operation ?? [];
  if (parts.length === 1 && parts[0] === 'staffing-demand') {
    return proxyFeaturePut({ request, path: '/v1/schedules/staffing-demand', kind: 'staffing-demand' });
  }
  const cycleId = parts.length === 4
    && parts[0] === 'cycles'
    && parts[2] === 'availability'
    && parts[3] === 'me'
    ? managerCaseId(parts[1])
    : null;
  if (!cycleId) {
    return managerError(404, 'schedule_route_not_found', '지원하지 않는 근무표 변경입니다.', false, '근무표에서 다시 선택해 주세요.');
  }
  return proxyFeaturePut({
    request,
    path: `/v1/schedules/cycles/${cycleId}/availability/me`,
    kind: 'schedule-availability',
  });
}
