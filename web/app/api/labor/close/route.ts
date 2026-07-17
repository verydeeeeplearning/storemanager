import { managerError, proxyManagerGet, storeMonthQuery } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const query = storeMonthQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(400, 'invalid_labor_close_query', '급여 마감 조회 조건이 올바르지 않습니다.', false, '매장과 월을 다시 선택해 주세요.');
  }
  return proxyManagerGet({ ...context, path: '/v1/labor/close', requestSignal: request.signal, query });
}
