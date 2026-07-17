import { managerError, proxyManagerGet, storeDateQuery } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const query = storeDateQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(400, 'invalid_daily_status_query', '일일 운영 조회 조건이 올바르지 않습니다.', false, '매장과 날짜를 다시 선택해 주세요.');
  }
  return proxyManagerGet({ ...context, path: '/v1/operations/daily-status', requestSignal: request.signal, query });
}
