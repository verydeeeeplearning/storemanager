import { managerError, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';
import { operationsGetTarget, operationsPostTarget } from '@/lib/operation-routes';

/**
 * 운영(F02) BFF — catch-all.
 *
 * 🔒 **경로 판정은 여기 없다.** `lib/operation-routes` 의 순수 함수가 한다 — 허용목록은
 *    보안 표면이고, 핸들러 안에 두면 라우트를 띄우지 않고는 검증할 수 없다. 실제로 그
 *    상태로 **테스트가 0건**이었다(PLAN_54 C5 Phase 3 에서 꺼냈다).
 */

import { effectiveQuery, operationStoreId } from '@/lib/operation-scheduling';

type Context = { params: Promise<{ operation: string[] }> };

export async function GET(request: Request, { params }: Context) {
  const parts = (await params).operation;
  const storeId = operationStoreId(new URL(request.url).searchParams);
  if (!storeId) {
    return managerError(
      400,
      'invalid_operation_scope',
      '운영 조회 범위가 올바르지 않습니다.',
      false,
      '매장을 다시 선택해 주세요.',
    );
  }
  const path = operationsGetTarget(parts);
  if (!path) {
    return managerError(
      404,
      'operation_route_not_found',
      '지원하지 않는 운영 조회입니다.',
      false,
      '운영 현황에서 다시 선택해 주세요.',
    );
  }
  const query = path === '/v1/operations/declarations/effective'
    ? effectiveQuery(new URL(request.url).searchParams) : { storeId };
  if (!query) return managerError(400, 'invalid_declaration_query', '현재 기준 조회 범위가 올바르지 않습니다.', false, '매장과 오픈·마감을 다시 선택해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path, requestSignal: request.signal, query });
}

export async function POST(request: Request, { params }: Context) {
  const parts = (await params).operation;
  const target = operationsPostTarget(parts);
  if (!target) {
    return managerError(
      404,
      'operation_route_not_found',
      '지원하지 않는 운영 변경입니다.',
      false,
      '운영 세션에서 다시 선택해 주세요.',
    );
  }
  if (!target.needsStoreId) {
    return proxyFeaturePost(request, target.path, target.feature);
  }
  const storeId = operationStoreId(new URL(request.url).searchParams);
  if (!storeId) {
    return managerError(
      400,
      'invalid_operation_scope',
      '운영 변경 범위가 올바르지 않습니다.',
      false,
      '세션과 매장을 다시 선택해 주세요.',
    );
  }
  return proxyFeaturePost(request, target.path, target.feature, { storeId });
}
