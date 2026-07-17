import { managerCaseId, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ caseId: string }> };

export async function GET(request: Request, { params }: Context) {
  const caseId = managerCaseId((await params).caseId);
  if (!caseId) {
    return managerError(400, 'invalid_case_id', '케이스 식별자가 올바르지 않습니다.', false, '목록에서 케이스를 다시 선택해 주세요.');
  }
  const search = new URL(request.url).searchParams;
  const cursor = search.get('cursor');
  const limit = search.get('limit');
  if (
    (cursor !== null && !managerCaseId(cursor)) ||
    (limit !== null && (!/^\d+$/.test(limit) || Number(limit) < 1 || Number(limit) > 100))
  ) {
    return managerError(400, 'invalid_event_query', '타임라인 조회 조건이 올바르지 않습니다.', false, '타임라인을 처음부터 다시 조회해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: `/v1/manager/cases/${caseId}/events`,
    requestSignal: request.signal,
    query: {
      ...(cursor ? { cursor: managerCaseId(cursor)! } : {}),
      ...(limit ? { limit } : {}),
    },
  });
}
