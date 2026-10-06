import { describe, expect, it } from 'vitest';

import { featureMutation } from './manager-bff';
import type { ScheduleCycleView } from './ops-deep';
import {
  assignmentIssues,
  authoringOutcome,
  cycleBody,
  draftBody,
  emptyAssignment,
  SCHEDULE_RULESET_VERSION,
  selectableWeeks,
  weeksWithoutCycle,
  type AssignmentDraft,
} from './schedule-authoring';

const STORE = '00000000-0000-4000-8000-000000000001';

function cycle(overrides: Partial<ScheduleCycleView> = {}): ScheduleCycleView {
  return {
    id: 'c1',
    weekStart: '2026-07-13',
    status: 'planning',
    currentDraftVersion: 0,
    inputDeadline: null,
    ...overrides,
  };
}

function row(overrides: Partial<AssignmentDraft> = {}): AssignmentDraft {
  return { ...emptyAssignment('a1', '2026-07-14'), staffId: 'staff-1', ...overrides };
}

describe('selectableWeeks', () => {
  it('🔒 월요일만 고를 수 있다 — 주기 테이블이 `isodow=1` 을 CHECK 로 건다', () => {
    // 2026-07-15 는 수요일 → 그 주 월요일은 07-13.
    const weeks = selectableWeeks(new Date('2026-07-15T03:00:00Z'));
    expect(weeks).toEqual(['2026-07-13', '2026-07-20', '2026-07-27', '2026-08-03']);
  });

  it('🔒 한국시간 기준이다 — UTC 로 세면 경계 하루가 어긋난다', () => {
    // UTC 로는 아직 07-12(일요일)이지만 서울은 이미 07-13(월요일)이다.
    expect(selectableWeeks(new Date('2026-07-12T16:00:00Z'))[0]).toBe('2026-07-13');
  });
});

describe('weeksWithoutCycle', () => {
  it('이미 있는 주는 빼고 준다 — 같은 주를 두 번 만들 수 없다', () => {
    expect(weeksWithoutCycle(['2026-07-13', '2026-07-20'], [cycle()])).toEqual(['2026-07-20']);
  });

  it('🔒 주기가 없으면 전부 고를 수 있다', () => {
    expect(weeksWithoutCycle(['2026-07-13'], [])).toEqual(['2026-07-13']);
  });
});

describe('cycleBody', () => {
  it('🔒 시간대는 고르게 하지 않는다 — 잘못 고르면 근무표가 하루 종일 어긋난다', () => {
    expect(cycleBody({ storeId: STORE, weekStart: '2026-07-13', idempotencyKey: 'k' })).toEqual({
      store_id: STORE,
      week_start: '2026-07-13',
      timezone: 'Asia/Seoul',
      idempotency_key: 'k',
    });
  });

  it('날짜 모양이 아니면 만들지 않는다', () => {
    expect(cycleBody({ storeId: STORE, weekStart: '내일', idempotencyKey: 'k' })).toBeNull();
  });
});

describe('assignmentIssues', () => {
  it('🔒 배정이 0줄이면 낼 것이 없다 — 상류 `contains_a_proposal` 을 앞당긴다', () => {
    expect(assignmentIssues([])).toEqual(['배정을 한 줄 이상 넣어 주세요.']);
  });

  it('누구를 배정할지 안 골랐으면 막는다', () => {
    expect(assignmentIssues([row({ staffId: '' })])[0]).toContain('누구를 배정할지');
  });

  it('🔒 자정을 넘기는 근무는 여기서 만들 수 없다 — 조용히 넘기면 급여로 이어진다', () => {
    expect(assignmentIssues([row({ from: '22:00', to: '06:00' })])[0]).toContain(
      '끝나는 시각이 시작보다 빠릅니다',
    );
  });

  it('휴게 시간이 정수 범위를 벗어나면 막는다', () => {
    expect(assignmentIssues([row({ breakMinutes: '1500' })])[0]).toContain('1440분');
    expect(assignmentIssues([row({ breakMinutes: '30.5' })])[0]).toContain('정수');
  });

  it('같은 키가 두 번 있으면 막는다 — 상류가 원인 없는 422 를 준다', () => {
    expect(assignmentIssues([row(), row({ date: '2026-07-15' })])).toContain(
      '같은 배정이 두 번 들어 있습니다.',
    );
  });

  it('제대로 채운 한 줄이면 통과한다', () => {
    expect(assignmentIssues([row()])).toEqual([]);
  });
});

describe('draftBody', () => {
  it('🔒 `availability_basis` 는 항상 `missing` 이다 — 서버가 제출을 찾아 올려 준다', () => {
    const body = draftBody({ rows: [row()], expectedVersion: 2, idempotencyKey: 'k' });
    expect(body?.assignments).toEqual([
      {
        assignment_id: 'a1',
        staff_id: 'staff-1',
        start_at: '2026-07-14T09:00:00+09:00',
        end_at: '2026-07-14T18:00:00+09:00',
        break_minutes: 60,
        availability_basis: 'missing',
      },
    ]);
    expect(body?.expected_version).toBe(2);
  });

  it('🔒 규칙집합 버전을 매번 지어내지 않는다 — 도메인 상수의 미러다', () => {
    const body = draftBody({ rows: [row()], expectedVersion: 0, idempotencyKey: 'k' });
    expect(body?.ruleset_version).toBe(SCHEDULE_RULESET_VERSION);
    expect(SCHEDULE_RULESET_VERSION).toBe('f03.labor-constraints.v1');
  });

  it('⚠️ 공석은 이 화면이 선언하지 않는다 — 수요 입력이 아직 없다', () => {
    const body = draftBody({ rows: [row()], expectedVersion: 0, idempotencyKey: 'k' });
    expect(body?.uncovered_slots).toEqual([]);
  });

  it('막아야 하는 입력이면 본문을 만들지 않는다', () => {
    expect(draftBody({ rows: [], expectedVersion: 0, idempotencyKey: 'k' })).toBeNull();
    expect(draftBody({ rows: [row({ staffId: '' })], expectedVersion: 0, idempotencyKey: 'k' })).toBeNull();
  });
});

describe('authoringOutcome', () => {
  it('🔒 409 가 두 가지다 — 사용자가 할 행동이 서로 다르다', () => {
    expect(authoringOutcome(409, 'cycle').kind).toBe('exists');
    expect(authoringOutcome(409, 'draft').kind).toBe('stale');
    expect(authoringOutcome(409, 'cycle').message).toContain('이미 있습니다');
    expect(authoringOutcome(409, 'draft').message).toContain('새로 고친 뒤');
  });

  it('성공 문구가 다음 걸음을 말한다', () => {
    expect(authoringOutcome(201, 'cycle').message).toContain('직원이 근무 가능 입력을 낼 수 있습니다');
    expect(authoringOutcome(201, 'draft').message).toContain('확정을 막는 것');
  });

  it('권한 없음과 장애를 가른다', () => {
    expect(authoringOutcome(403, 'draft').kind).toBe('denied');
    expect(authoringOutcome(500, 'draft').kind).toBe('failed');
  });
});


describe('published assignment proposal at the actual BFF body boundary', () => {
  it.each([null, 'front', undefined])('retains optional job role %s through the exact draft mutation', (role) => {
    const body = draftBody({
      rows: [{ key: 'published-assignment', staffId: 'staff-a', date: '2026-10-09', from: '09:30', to: '13:00', breakMinutes: '0', role }],
      expectedVersion: 6,
      idempotencyKey: 'revision-body-boundary',
    });
    expect(body).not.toBeNull();
    expect(featureMutation('schedule-draft', body)).toEqual(body);
    expect(featureMutation('schedule-draft', { ...body, actor_id: 'forged' })).toBeNull();
    expect(featureMutation('schedule-draft', { ...body, role: 'owner' })).toBeNull();
  });
});
