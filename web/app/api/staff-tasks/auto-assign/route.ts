import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 업무 자동배정 (PLAN_57 Phase 5).
 *
 * 🔴 **이 문이 없어서 점검 현황 화면이 근거 없는 주장을 하고 있었다.** `자동 처리된 것`
 *    이라는 제목으로 그리던 것은 `tasks.filter(overdue)` — 그냥 기한이 지난 업무 — 였고,
 *    봉투에 자동배정 표식이 아예 없었다.
 *
 * 🔒 **승인 대기열을 우회하지 않는다.** 업무 지시는 원래 점주의 직접 쓰기이고
 *    (`POST /v1/staff-tasks`) 거기에 승인 게이트가 있었던 적이 없다. 여기서 여는 것은
 *    *담당자 선택*이지 새로운 실행 권한이 아니다.
 *
 * ⚠️ **거절도 200 이다.** 정책이 없거나 근무자가 없으면 상류가 `status: "refused"` 와
 *    이유를 돌려준다 — 4xx 로 접으면 화면이 *"실패했습니다"* 라고 말하고, 점주는 그것을
 *    고장으로 읽는다([[permanent-block-vs-transient-failure]]).
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/staff-tasks/auto-assign', 'staff-task-auto-assign');
}
