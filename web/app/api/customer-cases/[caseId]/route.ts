import { managerCaseId, managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ caseId: string }> };

export async function GET(request: Request, { params }: Context) {
  const caseId = managerCaseId((await params).caseId);
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!caseId || !storeId) {
    return managerError(400, 'invalid_customer_case_scope', '고객 케이스 범위가 올바르지 않습니다.', false, '목록에서 케이스를 다시 선택해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: `/v1/customer-cases/${caseId}`, requestSignal: request.signal, query: { storeId } });
}
