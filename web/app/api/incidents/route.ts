import { incidentQuery, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const query = incidentQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(
      400,
      'invalid_incident_query',
      '사고 조회 조건이 올바르지 않습니다.',
      false,
      '매장과 상태를 다시 선택해 주세요.',
    );
  }
  return proxyManagerGet({
    ...context,
    path: '/v1/incidents',
    requestSignal: request.signal,
    query,
  });
}
