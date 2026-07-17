import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!storeId) return managerError(400, 'invalid_order_store', '발주 매장이 올바르지 않습니다.', false, '매장을 다시 선택해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: '/v1/ops/order-recommendations', requestSignal: request.signal, query: { storeId } });
}
