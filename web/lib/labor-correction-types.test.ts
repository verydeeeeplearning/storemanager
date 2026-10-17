/**
 * 근태 예외 파서 - 근무는 있었는데 기록이 없는 날의 후보 (P71-F020).
 *
 * 후보는 결근 확정이 아니다. 파서는 기존 정직성 가드(`employee_fault_confirmed: false`,
 * `employee_fault_inference: false`)를 그대로 지키고, 기록 행이 있는 예외와 문구로 구별한다.
 */
import { describe, expect, it } from 'vitest';

import { parseAttendanceExceptions } from './labor-correction-types';

const SHIFT = '3b750b4d-a174-5b23-b308-8bae0e625e1d';

function envelope(rows: unknown[], overrides: Record<string, unknown> = {}) {
  return {
    data: {
      store_id: 's',
      date_from: '2026-06-24',
      date_to: '2026-06-24',
      normal_records_folded: true,
      employee_fault_inference: false,
      normal_hidden_count: 0,
      exceptions: rows,
      ...overrides,
    },
  };
}

const candidate = (overrides: Record<string, unknown> = {}) => ({
  record_ref: `state:shifts:${SHIFT}`,
  shift_ref: `state:shifts:${SHIFT}`,
  candidate_basis: 'committed_shift_without_record',
  work_date: '2026-06-24',
  staff_id: 'staff-1',
  type: 'missing_in_or_record',
  status: 'record_missing',
  deterministic_basis: { late_minutes: 0, early_minutes: 0, planned_hours: 8, worked_hours: 0 },
  payroll_impact: true,
  employee_fault_confirmed: false,
  correction: null,
  ...overrides,
});

describe('parseAttendanceExceptions - 기록 없음 후보', () => {
  it('확정 근무에 기록이 없는 후보를 사실 문장으로 옮기고 결근이라고 쓰지 않는다', () => {
    const view = parseAttendanceExceptions(envelope([candidate()]));
    const item = view?.exceptions[0];

    expect(item?.type).toBe('missing_in_or_record');
    expect(item?.candidateBasis).toBe('committed_shift_without_record');
    expect(item?.factLine).toContain('확정 근무');
    expect(item?.factLine).toContain('확인이 필요');
    expect(item?.factLine).not.toContain('결근');
    expect(item?.correction).toBeNull();
  });

  it('기록 행이 있는 기록 누락 예외는 기존 문구 그대로이고 후보 표시가 없다', () => {
    const view = parseAttendanceExceptions(
      envelope([
        candidate({
          record_ref: 'state:attendance_records:78091c1f-970b-411f-9432-d6f1917a04ba',
          shift_ref: undefined,
          candidate_basis: undefined,
        }),
      ]),
    );
    const item = view?.exceptions[0];

    expect(item?.candidateBasis).toBeNull();
    expect(item?.factLine).toBe('출퇴근 기록이 없어요 · 사실 확인이 필요해요');
  });

  it('후보도 과실 단정 표시가 켜져 있으면 렌더를 거부한다', () => {
    expect(
      parseAttendanceExceptions(envelope([candidate({ employee_fault_confirmed: true })])),
    ).toBeNull();
    expect(
      parseAttendanceExceptions(envelope([candidate()], { employee_fault_inference: true })),
    ).toBeNull();
  });
});
