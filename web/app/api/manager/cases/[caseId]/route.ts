import { managerCaseId, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ caseId: string }> };

export async function GET(request: Request, { params }: Context) {
  const caseId = managerCaseId((await params).caseId);
  if (!caseId) {
    return managerError(400, 'invalid_case_id', '케이스 식별자가 올바르지 않습니다.', false, '목록에서 케이스를 다시 선택해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: `/v1/manager/cases/${caseId}`,
    requestSignal: request.signal,
  });
}
