import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const query = new URL(request.url).searchParams;
  const storeId = managerStoreId(query);
  const keys = [...query.keys()];
  const limit = query.get('limit');
  const sku = query.get('sku')?.trim();
  if (!storeId || keys.some(key => !['storeId', 'limit', 'sku'].includes(key))
    || new Set(keys).size !== keys.length
    || (limit !== null && (!/^[1-9]\d*$/.test(limit) || Number(limit) > 100))
    || (sku !== undefined && (!sku || sku.length > 200))) {
    return managerError(400, 'invalid_inventory_scope', '조회할 매장을 확인해 주세요.', false, '매장을 다시 선택해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: '/v1/inventory/demands', requestSignal: request.signal,
    query: { store_id: storeId, ...(limit !== null ? { limit } : {}), ...(sku ? { sku } : {}) } });
}

export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/inventory/demands', 'inventory-demand');
}
