import { describe, expect, it } from 'vitest';

import {
  attendanceStatusLabel,
  correctionDraftIssues,
  correctionOutcome,
  correctionRequestBody,
  emptyCorrectionDraft,
  koreaMonth,
  koreaTimestamp,
  parseAttendanceList,
  summarizeAttendance,
  type AttendanceRow,
} from './attendance-history';

const ROW: AttendanceRow = {
  id: '11111111-1111-4111-8111-111111111111',
  staffId: 'staff-1',
  workDate: '2026-08-14',
  status: 'record_missing',
  lateMinutes: 0,
  earlyMinutes: 0,
  workedHours: 0,
  plannedHours: 8,
  earlyLeaveReason: null,
};

function envelope(items: unknown[]) {
  return { status: 'ok', items };
}

function row(overrides: Record<string, unknown> = {}) {
  return {
    id: '11111111-1111-4111-8111-111111111111',
    staff_id: 'staff-1',
    work_date: '2026-08-14',
    status: 'on_time',
    late_minutes: 0,
    early_minutes: 0,
    worked_hours: 8,
    planned_hours: 8,
    early_leave_reason: null,
    ...overrides,
  };
}

describe('parseAttendanceList', () => {
  it('행을 읽고 최신 근무일이 먼저 오게 정렬한다', () => {
    const parsed = parseAttendanceList(envelope([
      row({ work_date: '2026-08-12' }),
      row({ id: '22222222-2222-4222-8222-222222222222', work_date: '2026-08-15' }),
    ]));
    expect(parsed?.map((item) => item.workDate)).toEqual(['2026-08-15', '2026-08-12']);
  });

  it('🔒 못 읽으면 null 이다 — 빈 배열이 아니다', () => {
    // 빈 배열로 접으면 화면이 "이 달에 기록 없음"을 그리고, 직원은 자기 근무가 기록되지
    // 않았다고 읽는다. 실패와 없음은 직원이 할 행동이 정반대다.
    expect(parseAttendanceList(null)).toBeNull();
    expect(parseAttendanceList({ status: 'ok' })).toBeNull();
    expect(parseAttendanceList({ items: 'nope' })).toBeNull();
  });

  it('진짜 빈 달은 빈 배열이다', () => {
    expect(parseAttendanceList(envelope([]))).toEqual([]);
  });

  it('🔒 이상한 행 하나가 한 달치를 감추지 않는다', () => {
    const parsed = parseAttendanceList(envelope([
      row({ id: 'not-a-uuid' }),
      row({ status: 'teleported' }),
      row({ work_date: '14/08/2026' }),
      row({ id: '33333333-3333-4333-8333-333333333333' }),
    ]));
    expect(parsed).toHaveLength(1);
    expect(parsed?.[0].id).toBe('33333333-3333-4333-8333-333333333333');
  });

  it('숫자가 비어 있어도 0 으로 읽는다', () => {
    const parsed = parseAttendanceList(envelope([
      row({ late_minutes: null, worked_hours: undefined, planned_hours: -3 }),
    ]));
    expect(parsed?.[0]).toMatchObject({ lateMinutes: 0, workedHours: 0, plannedHours: 0 });
  });
});

describe('상태 문구', () => {
  it('🔒 record_missing 을 "결근" 으로 부르지 않는다', () => {
    // 사실 확인 전 중립 상태다. 결근으로 그리면 직원은 무단결근으로 기록됐다고 읽는다 —
    // 정확히 그 행이 정정을 요청해야 할 대상인데.
    expect(attendanceStatusLabel('record_missing')).toBe('기록 없음');
    expect(attendanceStatusLabel('confirmed_absence')).toBe('결근(확인됨)');
  });
});

describe('koreaTimestamp', () => {
  it('오프셋을 명시한다 — 없으면 백엔드가 422 로 거절한다', () => {
    expect(koreaTimestamp('2026-08-14', '09:30')).toBe('2026-08-14T09:30:00+09:00');
  });

  it('야간 근무는 다음 날로 넘긴다 — 달을 넘는 경우까지', () => {
    expect(koreaTimestamp('2026-08-31', '06:00', true)).toBe('2026-09-01T06:00:00+09:00');
  });

  it('형식이 아니면 null', () => {
    expect(koreaTimestamp('2026-08-14', '9:30')).toBeNull();
    expect(koreaTimestamp('2026-08-14', '24:00')).toBeNull();
    expect(koreaTimestamp('2026/08/14', '09:30')).toBeNull();
  });
});

describe('correctionDraftIssues', () => {
  it('사유가 없으면 막는다', () => {
    const issues = correctionDraftIssues({ ...emptyCorrectionDraft, actualIn: '09:00' }, ROW.workDate);
    expect(issues).toContain('정정 사유를 적어 주세요.');
  });

  it('🔒 고칠 항목이 하나도 없으면 막는다 — 빈 proposedChange 는 422 다', () => {
    const issues = correctionDraftIssues({ ...emptyCorrectionDraft, reason: '깜빡했습니다' }, ROW.workDate);
    expect(issues).toContain('무엇을 고쳐야 하는지 한 가지 이상 골라 주세요.');
  });

  it('한 항목이라도 있으면 통과한다', () => {
    expect(correctionDraftIssues(
      { ...emptyCorrectionDraft, status: 'on_time', reason: '정상 출근했습니다' },
      ROW.workDate,
    )).toEqual([]);
  });

  it('🔒 퇴근이 출근보다 빠르면 막고, 자동으로 다음 날로 넘기지 않는다', () => {
    // 조용히 넘기면 09:00→08:00 오타가 23시간 근무가 되고 그건 급여로 이어진다.
    const issues = correctionDraftIssues(
      { ...emptyCorrectionDraft, actualIn: '09:00', actualOut: '08:00', reason: '오타' },
      ROW.workDate,
    );
    expect(issues.some((issue) => issue.includes('퇴근은 다음 날'))).toBe(true);
  });

  it('야간 근무를 명시하면 통과한다', () => {
    expect(correctionDraftIssues(
      { ...emptyCorrectionDraft, actualIn: '22:00', actualOut: '06:00', overnight: true, reason: '야간' },
      ROW.workDate,
    )).toEqual([]);
  });

  it('휴게 시간 범위를 지킨다', () => {
    const issues = correctionDraftIssues(
      { ...emptyCorrectionDraft, breakMinutes: '2000', reason: '휴게 정정' },
      ROW.workDate,
    );
    expect(issues.some((issue) => issue.includes('휴게'))).toBe(true);
  });
});

describe('correctionRequestBody', () => {
  const base = {
    storeId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    staffId: 'staff-1',
    row: ROW,
    idempotencyKey: 'correction-0000-1111',
  };

  it('🔒 camelCase 본문을 만든다 — 이 키 이름이 화면에 흩어지면 반드시 한 곳이 틀린다', () => {
    const body = correctionRequestBody({
      ...base,
      draft: { ...emptyCorrectionDraft, actualIn: '09:00', actualOut: '18:00', breakMinutes: '60', reason: '  지문 인식 실패  ' },
    });
    expect(body).toEqual({
      storeId: base.storeId,
      staffId: 'staff-1',
      originalAttendanceId: ROW.id,
      proposedChange: {
        actualIn: '2026-08-14T09:00:00+09:00',
        actualOut: '2026-08-14T18:00:00+09:00',
        breakMinutes: 60,
      },
      reason: '지문 인식 실패',
      evidenceRefs: [],
      idempotencyKey: 'correction-0000-1111',
    });
  });

  it('비어 있는 항목은 본문에 넣지 않는다', () => {
    const body = correctionRequestBody({
      ...base,
      draft: { ...emptyCorrectionDraft, status: 'on_time', reason: '정상 출근' },
    });
    expect(body?.proposedChange).toEqual({ status: 'on_time' });
  });

  it('검증에 걸리면 만들지 않는다', () => {
    expect(correctionRequestBody({ ...base, draft: emptyCorrectionDraft })).toBeNull();
  });
});

describe('correctionOutcome', () => {
  it('🔒 409 는 실패가 아니라 "이미 접수됨" 이다', () => {
    // 목록 엔드포인트가 없어 버튼을 미리 잠글 수 없다 — 이 갈래가 유일한 방어다.
    const outcome = correctionOutcome(409, { code: 'manager_upstream_409' });
    expect(outcome.kind).toBe('already');
    expect(outcome.message).toContain('이미 접수된');
    expect(outcome.message).not.toContain('다시 시도');
  });

  it('플래그가 꺼진 것과 일반 실패를 구별한다', () => {
    expect(correctionOutcome(503, { featureFlag: 'F04_ATTENDANCE_CORRECTIONS' }).kind).toBe('gated');
    expect(correctionOutcome(503, { code: 'manager_upstream_not_configured' }).kind).toBe('failed');
  });

  it('403 은 본인 것만 가능하다는 뜻이다', () => {
    expect(correctionOutcome(403, {}).kind).toBe('denied');
  });

  it('성공은 접수라고 말한다 — 반영이 아니다', () => {
    const outcome = correctionOutcome(201, {});
    expect(outcome.kind).toBe('ok');
    expect(outcome.message).toContain('접수');
  });
});

describe('koreaMonth', () => {
  it('🔒 UTC 로 전날이어도 한국 달을 준다', () => {
    // 2026-09-01 00:30 KST = 2026-08-31 15:30 UTC. UTC 로 읽으면 8월을 조회한다.
    expect(koreaMonth(new Date('2026-08-31T15:30:00Z'))).toBe('2026-09');
    expect(koreaMonth(new Date('2026-08-31T14:30:00Z'))).toBe('2026-08');
  });
});

describe('점주가 매장 전체를 볼 때 (PLAN_54 C6 Phase 2)', () => {
  // 🔴 이 파서는 **직원 한 사람**을 위해 만들어져 `staff_id` 를 통째로 버렸다. 같은
  //    엔드포인트를 점주가 부르면 매장 전원의 한 달이 오는데(`list_attendance` 는 직원
  //    호출일 때만 본인으로 좁힌다), 누구 것인지가 없으면 그 목록은 읽을 수 없다.
  it('🔒 누구의 기록인지 싣는다', () => {
    const parsed = parseAttendanceList(envelope([row({ staff_id: 'staff-7' })]));
    expect(parsed?.[0].staffId).toBe('staff-7');
  });

  it('🔒 누구 것인지 모르는 행은 버린다', () => {
    // 점주 화면에서 주인 없는 행은 아무 행동으로도 이어지지 않는다. 남겨 두면
    // "이름 없는 지각 1건" 이 되어 누구를 확인해야 하는지 알 수 없다.
    expect(parseAttendanceList(envelope([row({ staff_id: undefined })]))).toEqual([]);
    expect(parseAttendanceList(envelope([row({ staff_id: '' })]))).toEqual([]);
  });

  it('사람별로 묶고 확인이 필요한 건수를 센다', () => {
    const parsed = parseAttendanceList(envelope([
      row({ staff_id: 'staff-1', work_date: '2026-08-12', status: 'late', late_minutes: 12 }),
      row({ id: '22222222-2222-4222-8222-222222222222', staff_id: 'staff-1', work_date: '2026-08-13' }),
      row({ id: '33333333-3333-4333-8333-333333333333', staff_id: 'staff-2', work_date: '2026-08-13', status: 'record_missing' }),
    ]));
    const summary = summarizeAttendance(parsed ?? []);
    expect(summary.map((item) => item.staffId)).toEqual(['staff-1', 'staff-2']);
    expect(summary[0]).toMatchObject({ total: 2, attention: 1, lateMinutes: 12 });
    expect(summary[1]).toMatchObject({ total: 1, attention: 1, lateMinutes: 0 });
  });

  it('🔒 "정상"과 "스케줄 외 근무"는 확인 대상이 아니다', () => {
    // 확인이 필요한 것만 세는 것이 요점이다 — 전부 세면 숫자가 늘 큰 수라
    // 점주가 보지 않게 된다. `unscheduled` 는 사실 기록이지 예외가 아니다.
    const parsed = parseAttendanceList(envelope([
      row({ staff_id: 'staff-1', status: 'on_time' }),
      row({ id: '22222222-2222-4222-8222-222222222222', staff_id: 'staff-1', work_date: '2026-08-13', status: 'unscheduled' }),
    ]));
    expect(summarizeAttendance(parsed ?? [])[0].attention).toBe(0);
  });

  it('사람이 많으면 확인 건수가 많은 순으로 올린다', () => {
    const parsed = parseAttendanceList(envelope([
      row({ staff_id: 'staff-1', status: 'on_time' }),
      row({ id: '22222222-2222-4222-8222-222222222222', staff_id: 'staff-2', work_date: '2026-08-13', status: 'confirmed_absence' }),
    ]));
    expect(summarizeAttendance(parsed ?? []).map((item) => item.staffId)).toEqual(['staff-2', 'staff-1']);
  });
});
