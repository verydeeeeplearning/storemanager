/**
 * 직원 화면의 **표시 변환** — `app/index.tsx`에서 추출 (PLAN_47 2.1).
 *
 * 순수 함수만 모은다. 화면 안에 있으면 `node --test lib/*.test.mjs`가 못 덮는다.
 *
 * 🔒 여기서 지키는 원칙 하나: **모르는 값을 아는 척 그리지 않는다.**
 * 파싱 실패한 시각을 "방금"으로, 마감 없음을 "지금 마감"으로 그리면 직원이 잘못 움직인다.
 */

export type ClockState = 'not_clocked_in' | 'clocked_in' | 'clocked_out';

/** 네트워크 계층 실패인가. `fetch`는 오프라인일 때 `TypeError`를 던진다. */
export function isOfflineFailure(error: unknown): boolean {
  return error instanceof TypeError;
}

/**
 * 업무 마감 안내 문구.
 *
 * 🔒 `due_at`이 없거나 파싱 불가면 **시각을 지어내지 않고** 그 사실에 맞는 문구를 준다.
 */
export function taskDetail(dueAt: string | null | undefined): string {
  if (!dueAt) return '완료하면 운영 현황에 즉시 반영됩니다.';
  const due = new Date(dueAt);
  if (Number.isNaN(due.getTime())) return '마감 시간이 등록되어 있습니다.';
  return `${due.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' })}까지`;
}

export function clockLabel(state: ClockState | string): string {
  if (state === 'clocked_in') return '근무 중';
  if (state === 'clocked_out') return '퇴근 완료';
  return '출근 전';
}

/**
 * API 시각 표시.
 *
 * 🔒 파싱 실패 시 **원문을 그대로** 돌려준다 — 임의의 대체 시각을 만들지 않는다.
 * 이상한 값이 보이는 편이 그럴듯한 거짓 시각보다 낫다.
 */
export function formatApiTimestamp(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString('ko-KR', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export const EARLY_LEAVE_REASON_HINT = '조기 퇴근이면 사유를 입력해 주세요.';

/**
 * 서버 오류를 사용자 문구로 옮긴다.
 *
 * 서버의 `invalid_or_incomplete_input`은 직원에게 아무 의미가 없다 — 실제로 필요한 행동
 * ("사유를 입력하라")로 바꿔 준다. 그 외에는 **서버 문구를 그대로 쓴다**(우리가 지어내지 않는다).
 */
export function apiErrorMessage(detail: string | undefined, status: number): string {
  const fallback = `운영 API가 ${status}로 응답했습니다.`;
  const message = detail ?? fallback;
  return message === 'invalid_or_incomplete_input' ? EARLY_LEAVE_REASON_HINT : message;
}

export const INPUT_ERROR_FALLBACK = '입력값을 확인해 주세요.';

/**
 * 입력 빌더가 던진 예외를 사용자 문구로.
 *
 * 🔒 `Error`가 아닌 것(문자열·객체)을 던진 경우 **그 값을 화면에 싣지 않는다** —
 * 무엇이 들어 있을지 모르는 값이 사용자에게 그대로 보이면 안 된다.
 */
export function inputErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : INPUT_ERROR_FALLBACK;
}
