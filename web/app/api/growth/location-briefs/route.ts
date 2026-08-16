import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!storeId) {
    return managerError(
      400,
      'invalid_location_store',
      '입지 브리프를 볼 매장이 올바르지 않습니다.',
      false,
      '매장을 다시 선택해 주세요.',
    );
  }
  return proxyManagerGet({
    ...context,
    path: '/v1/growth/location-briefs',
    requestSignal: request.signal,
    query: { storeId },
  });
}
