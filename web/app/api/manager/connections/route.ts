import { managerError, managerStoreId, proxyManagerGet, proxyManagerJson } from '@/lib/manager-bff';
import { invalidManagerRequest, readBoundedJson } from '@/lib/manager-conversation-route';
import { CONNECTION_UPSTREAM_DETAILS, connectionAddMutation } from '@/lib/manager-connection-mutations';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (storeId === null) {
    return managerError(400, 'invalid_connection_scope', '연결 조회 범위가 올바르지 않습니다.', false, '허용된 매장을 다시 선택해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: '/v1/manager/connections',
    requestSignal: request.signal,
    query: storeId ? { storeId } : {},
  });
}

/**
 * 연결 추가 (P71-F049 L2). 알려진 칸만 통과시키고 자격 증명이 될 수 있는 값은 BFF 에서 끊는다.
 * 매장 범위, 역할, 중복 정책의 판단은 백엔드가 한다.
 */
export async function POST(request: Request) {
  const body = connectionAddMutation(await readBoundedJson(request));
  if (!body || new URL(request.url).searchParams.size) {
    return invalidManagerRequest('invalid_connection', '연결 요청 내용을 다시 확인해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerJson({
    ...context,
    path: '/v1/manager/connections',
    body,
    upstreamDetails: CONNECTION_UPSTREAM_DETAILS,
    requestSignal: request.signal,
  });
}
