/**
 * 직원 화면 **차단 사유 판정** — `app/index.tsx`에서 추출 (PLAN_47 2.1).
 *
 * 화면은 세 가지 이유로 잠긴다: API 주소 미설정 · 권한 범위 실패 · 알 수 없음.
 * 원본은 이 판정이 JSX 중간의 삼항 연산자 안에 있어 **테스트가 닿지 않았다.**
 *
 * 🔒 **우선순위가 의미를 만든다.** API 주소가 없으면 권한 범위를 논할 수 없다 —
 * 그 상태에서 "권한이 없습니다"라고 말하면 사용자가 계정 문제로 오해하고 엉뚱한 곳을 고친다.
 * 그래서 설정 문제를 먼저 말한다.
 */

import { SCOPE_FAILURE_REASON, type ScopeFailure, type StaffScope } from './staff-session.ts';

export const MISSING_API_BASE_REASON = 'EXPO_PUBLIC_STOREOS_API_URL이 설정되지 않았습니다.';
export const UNKNOWN_SCOPE_REASON = '직원 권한 범위를 확인할 수 없습니다.';

export type GateInput = {
  hasApiBase: boolean;
  scopeResult: StaffScope | ScopeFailure | null | undefined;
};

/**
 * 잠금 화면에 보여줄 사유. 잠글 이유가 없으면 `null`.
 *
 * 🔒 실패 사유는 `verifiedStaffScope`가 준 문구를 그대로 쓴다 — 여기서 새로 지어내면
 * 두 곳이 서로 다른 말을 하게 된다.
 */
export function accessBlockedReason(input: GateInput): string | null {
  if (!input.hasApiBase) return MISSING_API_BASE_REASON;
  const scope = input.scopeResult;
  if (scope && scope.ok) return null;
  if (scope && !scope.ok) return scope.reason || SCOPE_FAILURE_REASON;
  return UNKNOWN_SCOPE_REASON;
}
