import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const query = new URL(request.url).searchParams;
  const storeId = managerStoreId(query);
  const sku = query.get('sku');
  if (!storeId || [...query.keys()].some(key => !['storeId', 'sku'].includes(key))
    || (sku !== null && (!sku.trim() || sku.length > 200))) {
    return managerError(400, 'invalid_inventory_scope', '조회할 매장과 품목을 확인해 주세요.', false, '매장을 다시 선택해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: '/v1/inventory/reservations', requestSignal: request.signal,
    query: { store_id: storeId, ...(sku === null ? {} : { sku }) } });
}

export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/inventory/reservations', 'stock-reservation');
}
