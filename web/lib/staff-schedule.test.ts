import { describe, expect, it } from 'vitest';

import {
  emptyScheduleNotice,
  koreaWeek,
  parseStaffSchedule,
  type CycleState,
} from './staff-schedule';

function envelope(overrides: Record<string, unknown> = {}) {
  return {
    data: {
      store_id: 's',
      date_from: '2026-07-13',
      date_to: '2026-07-19',
      cycle_state: 'published',
      shifts: [],
      vacancies: [],
      ...overrides,
    },
  };
}

describe('F3 — 근무표 파싱', () => {
  it('확정 시프트를 읽는다', () => {
    const parsed = parseStaffSchedule(
      envelope({
        shifts: [
          {
            shift_id: 'shift-1',
            start_at: '2026-07-14T00:00:00Z',
            end_at: '2026-07-14T08:00:00Z',
            break_minutes: 60,
            role: 'hall',
          },
        ],
      }),
    );
    expect(parsed?.shifts).toHaveLength(1);
    expect(parsed?.shifts[0].breakMinutes).toBe(60);
    expect(parsed?.shifts[0].role).toBe('hall');
  });

  it('🔴 모르는 모양은 `null` — 빈 근무표가 **아니다**', () => {
    // 빈 근무표로 접으면 파싱 실패가 "이번 주는 근무가 없습니다" 로 보이고,
    // 출근해야 할 직원이 안 나온다. 이 화면에서 가장 비싼 오해다.
    expect(parseStaffSchedule(null)).toBeNull();
    expect(parseStaffSchedule({})).toBeNull();
    expect(parseStaffSchedule(envelope({ cycle_state: 'weird' }))).toBeNull();
    expect(parseStaffSchedule(envelope({ shifts: 'nope' }))).toBeNull();
    expect(parseStaffSchedule(envelope({ vacancies: undefined }))).toBeNull();
  });

  it('빈 목록은 성공이다 — `null` 과 구분된다', () => {
    const parsed = parseStaffSchedule(envelope());
    expect(parsed).not.toBeNull();
    expect(parsed!.shifts).toEqual([]);
  });

  it('필드가 빠진 행은 버린다 — 시각 없는 근무를 그리지 않는다', () => {
    const parsed = parseStaffSchedule(
      envelope({ shifts: [{ shift_id: 'x' }, { start_at: '2026-07-14T00:00:00Z' }] }),
    );
    expect(parsed?.shifts).toEqual([]);
  });

  it('공석은 id·시각만 담는다 — 결근자·후보 순위가 들어올 자리가 없다', () => {
    const parsed = parseStaffSchedule(
      envelope({
        vacancies: [
          {
            vacancy_id: 'v-1',
            shift_start_at: '2026-07-15T00:00:00Z',
            shift_end_at: '2026-07-15T08:00:00Z',
            staff_id: '결근자',
            candidate_order: ['a', 'b'],
          },
        ],
      }),
    );
    expect(parsed?.vacancies).toEqual([
      { vacancyId: 'v-1', startAt: '2026-07-15T00:00:00Z', endAt: '2026-07-15T08:00:00Z' },
    ]);
  });
});

describe('F3 — 비었을 때 무엇을 말하나 (D-E)', () => {
  it('🔴 세 경우가 서로 다른 안내다', () => {
    const notices = (['published', 'in_progress', 'none'] as CycleState[]).map(
      emptyScheduleNotice,
    );
    expect(new Set(notices).size).toBe(3);
    expect(notices[0]).toContain('배정된 근무가 없습니다');
    // 결정 D-E: 초안 대신 "만드는 중" 을 말하고 확정되면 알린다.
    expect(notices[1]).toContain('만드는 중');
    expect(notices[2]).toContain('확인');
  });

  it('🔒 "만드는 중" 은 초안 내용을 약속하지 않는다', () => {
    const notice = emptyScheduleNotice('in_progress');
    for (const leak of ['초안', '후보', '순위']) {
      expect(notice).not.toContain(leak);
    }
  });
});

describe('F3 — 주간 범위', () => {
  it('🔒 월요일에서 시작한다 — `schedule_cycles.week_start` 가 `isodow=1` 을 CHECK 한다', () => {
    // 2026-07-16 은 목요일 → 그 주의 월요일은 07-13.
    expect(koreaWeek(new Date('2026-07-16T03:00:00Z'))).toEqual({
      from: '2026-07-13',
      to: '2026-07-19',
    });
  });

  it('월요일 당일도 그 주다', () => {
    expect(koreaWeek(new Date('2026-07-13T03:00:00Z')).from).toBe('2026-07-13');
  });

  it('일요일은 **다음 주가 아니다** — 월요일 시작 규칙의 경계', () => {
    expect(koreaWeek(new Date('2026-07-19T03:00:00Z'))).toEqual({
      from: '2026-07-13',
      to: '2026-07-19',
    });
  });

  it('🔒 KST 로 계산한다 — UTC 늦은 밤은 한국에서 이미 다음 날이다', () => {
    // 2026-07-19T16:00Z = KST 07-20 01:00 (월요일) → 새 주가 시작된다.
    expect(koreaWeek(new Date('2026-07-19T16:00:00Z')).from).toBe('2026-07-20');
  });
});
