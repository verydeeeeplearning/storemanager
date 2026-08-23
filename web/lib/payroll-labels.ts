/**
 * F04 **급여 마감** 어휘의 우리말 (PLAN_54 C6 Phase 7 · `lab01`).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 급여 화면이 상류 코드를 **그대로** 그리고 있었다. 점주가 읽던 문장:
 *
 *     상태  blocked_pending_independent_review
 *     급여 검토 초안 · 3f2a…   blocked_pending_independent_review
 *     attendance_correction_unresolved
 *     independent_lab01_ed25519_review_missing_or_invalid
 *
 * C6 Phase 1 이 근무표 위반 코드에서 고친 것과 같은 병인데, 여기는 더 나쁘다 —
 * **급여**는 점주가 가장 불안해하는 화면이고, 금액이 가려진 이유를 못 읽으면 남는 인상은
 * *"고장 났다"* 하나뿐이다.
 *
 * 🔒 **상태(`state`)는 여기서 번역하지 않는다.** 상류가 같은 응답에 `completion_language`
 *    로 우리말을 이미 실어 보내고 있었고, 화면은 그 옆의 영문 코드를 골라 그리고 있었다.
 *    번역표를 하나 더 만들면 우리말이 두 곳에서 따로 자란다 — 그 필드를 읽는 것이 맞다.
 *
 * 값 대조의 정본은 `test/harness/test_contract_enum_label_parity.py` 다.
 */

/** 초안별 검토 상태 (`payroll_close_gate.PAYROLL_REVIEW_STATUSES`). */
export const PAYROLL_REVIEW_STATUS_LABEL: Record<string, string> = {
  blocked_pending_independent_review: '독립 전문가 검수 대기',
  blocked_correction_recalculation_required: '정정 반영 후 재계산 필요',
  independent_review_verified: '독립 전문가 검수 완료',
};

/** 초안에 붙는 경고 (`payroll_close_gate.PAYSLIP_WARNING_CODES`). */
export const PAYROLL_WARNING_LABEL: Record<string, string> = {
  attendance_correction_unresolved: '이 직원의 근태 정정이 아직 처리되지 않았습니다',
  approved_correction_not_bound_to_this_draft: '승인된 정정이 이 초안에 반영됐다는 근거가 없습니다',
};

/** 금액 노출을 막는 사유 (`operations.PAYROLL_CLOSE_BLOCKERS`). */
export const PAYROLL_BLOCKER_LABEL: Record<string, string> = {
  independent_lab01_ed25519_review_missing_or_invalid:
    '독립 노무 전문가의 서명 검수가 아직 없습니다 — 금액은 그전까지 공개하지 않습니다.',
  approved_rate_or_holiday_provenance_missing:
    '적용할 요율·공휴일 규칙이 서명된 검수본과 일치하지 않습니다.',
  attendance_corrections_unresolved: '처리되지 않은 근태 정정이 남아 있습니다.',
  approved_correction_not_bound_to_payroll_draft:
    '승인된 정정이 이 달 초안에 반영됐다는 근거가 없습니다.',
};

/**
 * 막힌 것을 **푸는 방법** (`operations.PAYROLL_CLOSE_ACTIONS`).
 *
 * 🔴 상류는 이것을 `available_actions` 로 계속 보내 왔는데 화면이 한 번도 읽지 않았다.
 *    "막혔습니다" 만 있고 "이렇게 하면 열립니다" 가 없으면 점주는 기다리는 것 말고 할
 *    수 있는 일이 없다.
 */
export const PAYROLL_ACTION_LABEL: Record<string, string> = {
  resolve_attendance_corrections: '남은 근태 정정을 근태 화면에서 처리하세요.',
  regenerate_payroll_review_draft: '정정을 반영해 이 달 초안을 다시 만드세요.',
  obtain_independent_expert_review: '독립 노무 전문가의 검수 서명을 받으세요.',
};

/**
 * 모르는 코드는 **감추지 않는다.**
 *
 * 🔒 번역이 없다고 빈 줄을 내면 점주는 막혔다는 사실 자체를 못 본다. 원문을 그대로
 *    보여 주는 편이 낫다 — 못생겼지만 참이고, 못생김이 번역 누락을 드러낸다.
 */
export function payrollLabel(map: Record<string, string>, code: string): string {
  return map[code] ?? code;
}
