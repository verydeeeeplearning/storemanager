import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

/**
 * 업무를 받을 수 있는 사람 (PLAN_54 C5 Phase 6).
 *
 * 🔴 **`/api/members` 와 다르다.** 그쪽은 구성원 명부(C4 Phase 6)이고 인증 id 를
 *    **일부러 싣지 않는다** — 그 화면이 필요로 하는 것은 "이게 나인가" 뿐이다.
 *    이쪽은 `staff_tasks.assignee_id` 에 그대로 넣을 값을 준다. 둘을 바꿔 꽂으면
 *    지시 폼의 선택지가 통째로 비거나(id 없음) 남의 매장 사람이 뜬다.
 *
 * ⚠️ 목록은 상류가 **일부러 좁게** 준다 — 감사자는 매장 멤버라 저장은 통과하지만
 *    자기 업무를 끝낼 수 없어서 선택지에 넣지 않는다(`TASK_UPDATE_ROLES`).
 */
export async function GET(request: Request) {
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!storeId) {
    return managerError(
      400,
      'invalid_store_scope',
      '매장 범위가 올바르지 않습니다.',
      false,
      '매장을 다시 선택해 주세요.',
    );
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: '/v1/control/assignable-members',
    requestSignal: request.signal,
    query: { storeId },
  });
}
