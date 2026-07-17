import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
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
