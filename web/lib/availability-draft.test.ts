import { describe, expect, it } from 'vitest';

import {
  availabilityBody,
  availabilityIssues,
  availabilityOutcome,
  draftFromSubmission,
  weekDays,
  type DayDraft,
} from './availability-draft';
import type { StaffAvailability } from './staff-schedule';

const WEEK = '2026-07-13';

function submission(overrides: Partial<StaffAvailability> = {}): StaffAvailability {
  return {
    cycleId: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
    weekStart: WEEK,
    timezone: 'Asia/Seoul',
    inputDeadline: null,
    version: 0,
    available: [],
    unavailable: [],
    ...overrides,
  };
}

function pick(days: readonly DayDraft[], date: string): DayDraft {
  const found = days.find((day) => day.date === date);
  if (!found) throw new Error(`${date} 가 없다`);
  return found;
}

describe('weekDays', () => {
  it('월요일부터 7일이다', () => {
    expect(weekDays(WEEK)).toEqual([
      '2026-07-13', '2026-07-14', '2026-07-15', '2026-07-16',
      '2026-07-17', '2026-07-18', '2026-07-19',
    ]);
  });

  it('🔒 주간이 없으면 빈 목록이다 — 임의의 주를 지어내지 않는다', () => {
    expect(weekDays('')).toEqual([]);
    expect(weekDays('nope')).toEqual([]);
  });
});

describe('draftFromSubmission', () => {
  it('🔴 이미 낸 것을 되돌린다 — 없으면 매번 처음부터 채워 이전 것을 덮어쓴다', () => {
    const days = draftFromSubmission(submission({
      version: 2,
      available: [{ startAt: '2026-07-14T09:00:00+09:00', endAt: '2026-07-14T18:00:00+09:00' }],
      unavailable: [{ startAt: '2026-07-16T00:00:00+09:00', endAt: '2026-07-16T23:59:00+09:00' }],
    }));
    expect(pick(days, '2026-07-14')).toEqual({
      date: '2026-07-14', choice: 'available', from: '09:00', to: '18:00',
    });
    expect(pick(days, '2026-07-16').choice).toBe('unavailable');
    // 고르지 않은 날은 미정으로 남는다 — 임의로 "가능" 을 채우지 않는다.
    expect(pick(days, '2026-07-15').choice).toBe('unset');
    expect(days).toHaveLength(7);
  });

  it('🔒 시각은 **한국시간**으로 되돌린다 — UTC 로 읽으면 9시간 어긋난다', () => {
    const days = draftFromSubmission(submission({
      available: [{ startAt: '2026-07-14T00:00:00Z', endAt: '2026-07-14T08:00:00Z' }],
    }));
    expect(pick(days, '2026-07-14')).toMatchObject({ from: '09:00', to: '17:00' });
  });

  it('낸 것이 없으면 7일 전부 미정이다', () => {
    expect(draftFromSubmission(submission()).every((day) => day.choice === 'unset')).toBe(true);
    expect(draftFromSubmission(submission())).toHaveLength(7);
  });
});

describe('availabilityIssues', () => {
  const base = draftFromSubmission(submission());

  function withDay(date: string, patch: Partial<DayDraft>): readonly DayDraft[] {
    return base.map((day) => (day.date === date ? { ...day, ...patch } : day));
  }

  it('🔒 전부 미정이면 낼 것이 없다 — 빈 제출은 이전 것을 통째로 지운다', () => {
    expect(availabilityIssues(base)).toEqual(['하루 이상 가능 또는 불가를 골라 주세요.']);
  });

  it('끝이 시작보다 빠르면 막는다', () => {
    const issues = availabilityIssues(withDay('2026-07-14', {
      choice: 'available', from: '18:00', to: '09:00',
    }));
    expect(issues).toEqual(['2026-07-14: 끝나는 시각이 시작보다 빠릅니다.']);
  });

  it('시각 형식이 틀리면 막는다', () => {
    const issues = availabilityIssues(withDay('2026-07-14', { choice: 'available', from: '9시' }));
    expect(issues[0]).toContain('24시간 형식');
  });

  it('미정인 날의 시각은 보지 않는다 — 안 내는 날이다', () => {
    expect(availabilityIssues(withDay('2026-07-15', { from: '99:99' }))).toEqual([
      '하루 이상 가능 또는 불가를 골라 주세요.',
    ]);
  });

  it('제대로 고른 하루면 통과한다', () => {
    expect(availabilityIssues(withDay('2026-07-14', { choice: 'available' }))).toEqual([]);
  });
});

describe('availabilityBody', () => {
  const days = draftFromSubmission(submission()).map((day) =>
    day.date === '2026-07-14'
      ? { ...day, choice: 'available' as const, from: '09:00', to: '18:00' }
      : day.date === '2026-07-16'
        ? { ...day, choice: 'unavailable' as const }
        : day,
  );

  it('🔒 키는 snake 다 — 바로 옆 근태 라우터는 camel 이라 손으로 적으면 반드시 틀린다', () => {
    const body = availabilityBody({ days, expectedVersion: 2, idempotencyKey: 'availability-1' });
    expect(Object.keys(body ?? {}).sort()).toEqual([
      'available_windows', 'expected_version', 'idempotency_key', 'unavailable_windows',
    ]);
  });

  it('🔒 오프셋을 **명시**한다 — 없으면 상류가 422 로 거절한다', () => {
    const body = availabilityBody({ days, expectedVersion: 0, idempotencyKey: 'availability-1' });
    expect(body?.available_windows).toEqual([
      { start_at: '2026-07-14T09:00:00+09:00', end_at: '2026-07-14T18:00:00+09:00' },
    ]);
    expect(body?.unavailable_windows).toEqual([
      { start_at: '2026-07-16T00:00:00+09:00', end_at: '2026-07-16T23:59:00+09:00' },
    ]);
  });

  it('🔒 가능과 불가는 **겹칠 수 없다** — 하루에 하나만 고르므로 구조적으로 불가능하다', () => {
    const body = availabilityBody({ days, expectedVersion: 0, idempotencyKey: 'availability-1' });
    const overlap = (body?.available_windows ?? []).some((left) =>
      (body?.unavailable_windows ?? []).some(
        (right) => left.start_at < right.end_at && right.start_at < left.end_at,
      ),
    );
    expect(overlap).toBe(false);
  });

  it('막아야 하는 입력이면 본문을 만들지 않는다', () => {
    expect(availabilityBody({ days: draftFromSubmission(submission()), expectedVersion: 0, idempotencyKey: 'a' })).toBeNull();
  });

  it('⚠️ 선호·기피는 **아직 입력받지 않는다** — 없는 칸을 만들어 놓고 버리지 않는다', () => {
    // 계약에는 있고 BFF 도 통과시킨다. 화면이 생기면 이 단언이 빨개지고, 그때
    // 이 줄을 지우는 것이 그 작업의 일부가 된다.
    const body = availabilityBody({ days, expectedVersion: 0, idempotencyKey: 'availability-1' });
    expect(body).not.toHaveProperty('preferred_windows');
    expect(body).not.toHaveProperty('avoid_windows');
  });
});

describe('availabilityOutcome', () => {
  it('🔒 409 는 실패가 아니라 **낡음**이다 — 재시도가 아니라 다시 불러와야 한다', () => {
    expect(availabilityOutcome(409)).toEqual({
      kind: 'stale',
      message: '이 입력은 그 사이 바뀌었습니다. 최신 상태를 불러온 뒤 다시 골라 주세요.',
    });
  });

  it('성공·권한없음·장애를 서로 다르게 말한다', () => {
    expect(availabilityOutcome(200).kind).toBe('ok');
    expect(availabilityOutcome(403).kind).toBe('denied');
    expect(availabilityOutcome(500).kind).toBe('failed');
  });
});
