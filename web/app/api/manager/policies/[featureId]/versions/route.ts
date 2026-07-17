import {
  managerError,
  managerFeatureId,
  managerStoreId,
  proxyManagerGet,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ featureId: string }> };

export async function GET(request: Request, { params }: Context) {
  const featureId = managerFeatureId((await params).featureId);
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!featureId || storeId === null) {
    return managerError(
      400,
      'invalid_policy_history_scope',
      '정책 이력 조회 범위가 올바르지 않습니다.',
      false,
      '기능과 매장 범위를 다시 선택해 주세요.',
    );
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: `/v1/manager/policies/${featureId}/versions`,
    requestSignal: request.signal,
    query: storeId ? { storeId } : {},
  });
}
