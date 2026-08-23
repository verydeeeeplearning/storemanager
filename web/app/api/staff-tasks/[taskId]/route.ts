import { managerCaseId, managerError } from '@/lib/manager-bff';
import { proxyFeaturePatch } from '@/lib/manager-feature-route';

/**
 * 업무 지시 상태 변경 (PLAN_54 C5 Phase 6).
 *
 * 🔴 **이 레포에서 BFF 를 통과하는 첫 `PATCH` 다.** 그전까지 `proxyManager` 가
 *    `'GET' | 'POST'` 뿐이라 백엔드의 비-POST 쓰기 7개는 통과할 길 자체가 없었다.
 *
 * 🔒 **경로 조각을 그대로 상류에 잇지 않는다.** UUID 로 검증하고 소문자로 정규화한 값만
 *    쓴다 — 안 그러면 이 라우트가 *"우리 인증을 붙여 백엔드 아무 데나 부르는 프록시"* 다.
 */

type Context = { params: Promise<{ taskId: string }> };

export async function PATCH(request: Request, { params }: Context) {
  const taskId = managerCaseId((await params).taskId);
  if (!taskId) {
    return managerError(
      404,
      'staff_task_not_found',
      '업무를 찾을 수 없습니다.',
      false,
      '업무 목록에서 다시 선택해 주세요.',
    );
  }
  return proxyFeaturePatch({
    request,
    path: `/v1/staff-tasks/${taskId}`,
    kind: 'staff-task-status',
  });
}
