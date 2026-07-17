import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!storeId) {
    return managerError(400, 'invalid_inventory_store', '재고 매장이 올바르지 않습니다.', false, '매장을 다시 선택해 주세요.');
  }
  return proxyManagerGet({ ...context, path: '/v1/inventory/status', requestSignal: request.signal, query: { store_id: storeId } });
}
