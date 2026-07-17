import {
  managerCaseQuery,
  managerError,
  proxyManagerGet,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const searchParams = new URL(request.url).searchParams;
  const query = managerCaseQuery(searchParams);
  if (!query) {
    return managerError(
      400,
      'invalid_case_query',
      '케이스 조회 조건이 올바르지 않습니다.',
      false,
      '기능, 상태, 조회 개수를 확인해 주세요.',
    );
  }
  return proxyManagerGet({
    ...context,
    path: '/v1/manager/cases',
    requestSignal: request.signal,
    searchParams,
    query,
  });
}
