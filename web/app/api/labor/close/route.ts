import { e2eLaborFixture } from '@/lib/labor-e2e';
import { managerError, proxyManagerGet, storeMonthQuery } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const query = storeMonthQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(400, 'invalid_labor_close_query', '급여 마감 조회 조건이 올바르지 않습니다.', false, '매장과 월을 다시 선택해 주세요.');
  }
  // E2E fixture는 자체 인증 게이트를 가진다 — upstream(apiUrl) 구성 없이 동작해야 하므로
  // managerProxyContext보다 앞에서 단락한다(SSOT §5, prod에서는 항상 undefined).
  const fixture = await e2eLaborFixture('close');
  if (fixture) return fixture;
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: '/v1/labor/close', requestSignal: request.signal, query });
}
