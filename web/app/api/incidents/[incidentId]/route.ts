import { managerCaseId, managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ incidentId: string }> };

export async function GET(request: Request, { params }: Context) {
  const incidentId = managerCaseId((await params).incidentId);
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!incidentId || !storeId) {
    return managerError(
      400,
      'invalid_incident_scope',
      '사고 범위가 올바르지 않습니다.',
      false,
      '사고 목록에서 다시 선택해 주세요.',
    );
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: `/v1/incidents/${incidentId}`,
    requestSignal: request.signal,
    query: { storeId },
  });
}
