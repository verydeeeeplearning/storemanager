import { managerError, managerStoreId, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

/**
 * 업무 지시 (PLAN_54 C5 Phase 6).
 *
 * 🔴 상류에 3라우트(`POST`·`GET`·`PATCH /v1/staff-tasks`)가 **다 있었는데** 웹 소비자가
 *    0건이었다. 알림 설정에는 *"업무 지시 — 새 업무가 배정되면 알려 드립니다"* 채널이
 *    있고 사용자가 켤 수 있었다. **켤 수는 있는데 배정할 자리가 없었다.**
 *
 * 🔒 **`storeId` 는 질의문자열로만 받는다.** 목록은 매장 범위가 곧 인가 범위라,
 *    범위 없이 부르면 무엇을 보여 줄지가 정해지지 않는다 — 상류도 필수로 요구한다.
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
    path: '/v1/staff-tasks',
    requestSignal: request.signal,
    query: { storeId },
  });
}

/** 🔒 매장은 **본문**에 있다 — 상류 `StaffTaskBody.storeId` 가 그렇게 받는다. */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/staff-tasks', 'staff-task');
}
