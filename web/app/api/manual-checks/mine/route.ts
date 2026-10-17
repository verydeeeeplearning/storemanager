import { clockTodayQuery, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

/**
 * 직원 본인의 최근 점검 사진, 현재 판정, 재확인 사유 (P71-F016).
 *
 * 🔒 백엔드가 `identity.actor_id` 로 **본인 제출만** 돌려준다. 조회 대상 직원을 받지 않으므로
 *    여기서도 전달할 것은 매장뿐이다. 매장 id 는 UUID 로 검증한 값만 상류에 붙인다.
 */
export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const query = clockTodayQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(
      400,
      'invalid_manual_check_query',
      '조회 조건이 올바르지 않습니다.',
      false,
      '매장을 다시 선택해 주세요.',
    );
  }
  return proxyManagerGet({
    ...context,
    path: '/v1/operations/manual-checks/mine',
    requestSignal: request.signal,
    query,
  });
}
