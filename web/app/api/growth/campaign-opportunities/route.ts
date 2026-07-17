import { managerError, proxyManagerGet, storeDateQuery } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const query = storeDateQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(
      400,
      'invalid_campaign_opportunity_query',
      '캠페인 기회 조회 조건이 올바르지 않습니다.',
      false,
      '매장과 날짜를 다시 선택해 주세요.',
    );
  }
  return proxyManagerGet({
    ...context,
    path: '/v1/growth/campaign-opportunities',
    requestSignal: request.signal,
    query,
  });
}
