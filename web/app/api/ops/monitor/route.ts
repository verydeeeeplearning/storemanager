import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const searchParams = new URL(request.url).searchParams;
  const storeId = managerStoreId(searchParams);
  if (!storeId) {
    return managerError(
      400,
      'invalid_monitor_store',
      '모니터링할 매장이 올바르지 않습니다.',
      false,
      '매장을 다시 선택해 주세요.',
    );
  }
  return proxyManagerGet({
    ...context,
    path: '/v1/ops/monitor',
    requestSignal: request.signal,
    query: { storeId },
  });
}
