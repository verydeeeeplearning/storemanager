import { describe, expect, it } from 'vitest';

import {
  decideOpsLoad,
  dayRange,
  judgmentLabel,
  parseChecklistBoard,
  parseScheduleBoard,
  seoulToday,
} from '@/lib/ops-deep';

describe('영업일 기준', () => {
  it('🔒 한국 자정 직후에도 오늘은 오늘이다', () => {
    // 2026-08-17 00:30 KST = 2026-08-16 15:30 UTC.
    // UTC 로 자르면 8/16 이 되어 조회가 하루 밀린다 — 오류 없이 조용히 틀린다.
    const justAfterMidnightKst = new Date('2026-08-16T15:30:00Z');
    expect(seoulToday(justAfterMidnightKst)).toBe('2026-08-17');
    expect(justAfterMidnightKst.toISOString().slice(0, 10)).toBe('2026-08-16');
  });

  it('앞으로 보는 범위는 오늘부터 시작한다', () => {
    expect(dayRange(14, new Date('2026-08-16T15:30:00Z'))).toEqual({
      from: '2026-08-17',
      to: '2026-08-31',
    });
  });

  it('뒤로 보는 범위는 오늘에서 끝난다', () => {
    expect(dayRange(-7, new Date('2026-08-16T15:30:00Z'))).toEqual({
      from: '2026-08-10',
      to: '2026-08-17',
    });
  });
});

/**
 * 심화 표면 투영 (PLAN_49 M4).
 *
 * 🔒 `confirmable` 이 근거 없이 참이 되면 화면은 "확정 가능"이라고 말하는데 서버는
 *    거절한다. 그 어긋남은 렌더로는 보이지 않으므로 여기서 고정한다.
 */

function draft(overrides: Record<string, unknown> = {}) {
  return {
    id: 'd1',
    version: 3,
    // 🔴 종전에는 `[{ assignment_id: 'a1' }, ...]` 로 충분했다 — 파서가 **개수만** 세고
    //    나머지를 버렸기 때문이다. 그래서 이 픽스처는 계약을 검사하는 것이 아니라
    //    그저 길이가 2 였다. 이제 근무표 매트릭스가 그 줄을 읽으므로(PLAN_55 C4)
    //    백엔드가 실제로 보내는 모양(`ScheduleAssignmentDTO`)을 그대로 쓴다.
    assignments: [
      {
        assignment_id: 'a1',
        staff_id: 'staff-1',
        start_at: '2026-08-25T00:00:00Z',
        end_at: '2026-08-25T09:00:00Z',
        role: '홀',
        break_minutes: 60,
      },
      {
        assignment_id: 'a2',
        staff_id: 'staff-2',
        start_at: '2026-08-26T00:00:00Z',
        end_at: '2026-08-26T08:00:00Z',
        role: null,
        break_minutes: 0,
      },
    ],
    uncovered_slots: [],
    hard_violations: [],
    blocking_inputs: [],
    approval_ready: true,
    ...overrides,
  };
}

/**
 * ⚠️ `cycles` 픽스처가 원래 `[{ id: 'c1' }]` 였다 — 파서가 개수만 셌으니 그것으로
 *    충분했지만, **계약에 없는 모양**이라 파서가 주기를 실제로 읽기 시작하자 곧바로
 *    빗나갔다. 지어낸 값은 지어낸 값끼리만 맞는다.
 */
function cycle(overrides: Record<string, unknown> = {}) {
  return {
    id: 'c1',
    week_start: '2026-07-13',
    status: 'planning',
    current_draft_version: 0,
    input_deadline: null,
    ...overrides,
  };
}

function scheduleEnvelope(drafts: Record<string, unknown>[], cycles = [cycle()]) {
  return {
    data: {
      external_effect_count: 0,
      static_prototype: false,
      current_drafts: drafts,
      confirmed_shifts: [{ id: 's1' }],
      cycles,
    },
  };
}

describe('parseScheduleBoard', () => {
  it('차단이 없고 서버가 준비됐다고 하면 확정 가능이다', () => {
    const board = parseScheduleBoard(scheduleEnvelope([draft()]));
    expect(board?.drafts[0].confirmable).toBe(true);
    // 🔒 공허한 통과 방지 — 실제로 초안이 투영됐는지.
    expect(board?.drafts).toHaveLength(1);
    expect(board?.drafts[0].assignmentCount).toBe(2);
    expect(board?.confirmedShiftCount).toBe(1);
  });

  it('🔒 법정 제약 위반이 있으면 확정 불가다', () => {
    const board = parseScheduleBoard(
      scheduleEnvelope([
        draft({
          // ⚠️ 이 픽스처는 원래 `REST_MINIMUM` 이라는 **계약에 없는 코드**였다. 그래서
          //    라벨이 빠져 있어도 이 테스트는 아무 말도 하지 않았다 — 지어낸 값은 지어낸
          //    값끼리만 맞는다. 정본(`ConstraintCode`)의 실제 값으로 바꾼다.
          hard_violations: [
            {
              code: 'insufficient_break',
              detail: '휴게 30분 미만',
              staff_id: 'staff-1',
              rule_ref: '근로기준법 제54조(휴게)',
            },
          ],
        }),
      ]),
    );
    expect(board?.drafts[0].confirmable).toBe(false);
    // 🔴 화면이 `insufficient_break` 를 **그대로** 띄우고 있었다.
    expect(board?.drafts[0].blockers[0].label).toBe('휴게시간 부족');
    // 무엇을 고쳐야 하는지 건별로 남는다 — 개수만으로는 고칠 수 없다.
    expect(board?.drafts[0].blockers[0].detail).toContain('휴게 30분 미만');
    expect(board?.drafts[0].blockers[0].detail).toContain('staff-1');
    // 🔴 조문을 통째로 버리고 있었다. 점주가 가장 알고 싶은 것이 *왜 못 하나* 다.
    expect(board?.drafts[0].blockers[0].detail).toContain('근로기준법 제54조(휴게)');
  });

  it('🔴 위반이 누구 것인지를 **이름**으로 말한다 (PLAN_56 Phase 7)', () => {
    // 🔴 실 데이터에서 `staff_id` 는 UUID 다. 확정을 막는 사유를 보여주는 자리에
    //    `3b750b4d-a174-… — 연속근무 7일` 이라고 적으면 점주는 고칠 수가 없다.
    const board = parseScheduleBoard(
      scheduleEnvelope([
        draft({
          assignments: [
            {
              assignment_id: 'a1',
              staff_id: '3b750b4d-a174-5b23-b308-8bae0e625e1d',
              staff_name: '박준호',
              start_at: '2026-08-25T00:00:00Z',
              end_at: '2026-08-25T09:00:00Z',
              role: '바리스타',
              break_minutes: 30,
            },
          ],
          hard_violations: [
            {
              code: 'consecutive_days_exceeded',
              detail: '연속근무 7일 > 6일(주휴일 미보장)',
              staff_id: '3b750b4d-a174-5b23-b308-8bae0e625e1d',
              rule_ref: '근로기준법 제55조(휴일)',
            },
          ],
        }),
      ]),
    );
    expect(board?.drafts[0].blockers[0].detail).toContain('박준호');
    expect(board?.drafts[0].blockers[0].detail).not.toContain('3b750b4d');
  });

  it('🔒 이름을 모르는 id 는 **그대로 둔다** — 지어낸 이름보다 낯선 id 가 낫다', () => {
    const board = parseScheduleBoard(
      scheduleEnvelope([
        draft({
          hard_violations: [
            {
              code: 'consecutive_days_exceeded',
              detail: '연속근무 7일',
              staff_id: 'staff-없는사람',
              rule_ref: '근로기준법 제55조(휴일)',
            },
          ],
        }),
      ]),
    );
    expect(board?.drafts[0].blockers[0].detail).toContain('staff-없는사람');
  });

  it('🔒 충돌 코드는 조문이 없다 — 빈 자리를 만들지 않는다', () => {
    // `detect_conflicts` 산출은 `rule_ref: null` 로 온다(실측 `schedules.py:_hard_violations`).
    // 없는 값을 그대로 이어붙이면 화면에 `staff-1 — … · ` 처럼 꼬리가 남는다.
    const board = parseScheduleBoard(
      scheduleEnvelope([
        draft({
          hard_violations: [
            {
              code: 'double_booking',
              detail: '09:00-13:00 과 겹칩니다',
              staff_id: 'staff-1',
              rule_ref: null,
            },
          ],
        }),
      ]),
    );
    expect(board?.drafts[0].blockers[0].label).toBe('근무 중복 배정');
    expect(board?.drafts[0].blockers[0].detail).toBe('staff-1 — 09:00-13:00 과 겹칩니다');
  });

  it('모르는 위반 코드는 원문으로라도 남긴다', () => {
    // 🔒 이 대역은 **런타임 안전망**이지 방어선이 아니다. 계약이 늘었는데 라벨을 안 만들면
    //    `test_contract_enum_label_parity` 가 CI 에서 먼저 빨개진다 — 여기까지 오지 않는다.
    const board = parseScheduleBoard(
      scheduleEnvelope([
        draft({
          hard_violations: [{ code: 'ohno', detail: '설명', staff_id: 'staff-1' }],
        }),
      ]),
    );
    expect(board?.drafts[0].blockers[0].label).toBe('ohno');
  });

  it('🔒 서버가 준비 안 됐다고 하면 차단이 없어도 확정 불가다', () => {
    const board = parseScheduleBoard(scheduleEnvelope([draft({ approval_ready: false })]));
    expect(board?.drafts[0].confirmable).toBe(false);
    expect(board?.drafts[0].blockers).toHaveLength(0);
  });

  it('입력 대기와 입력 변경도 차단 사유로 남는다', () => {
    const board = parseScheduleBoard(
      scheduleEnvelope([draft({ blocking_inputs: ['staff-2 근무가능 미제출'], input_stale: true })]),
    );
    expect(board?.drafts[0].blockers.map((b) => b.kind)).toEqual([
      'blocking_input',
      'input_stale',
    ]);
    expect(board?.drafts[0].confirmable).toBe(false);
  });

  it('🔒 위반 내용을 말할 수 없으면 초안 전체를 렌더하지 않는다', () => {
    expect(
      parseScheduleBoard(
        scheduleEnvelope([draft({ hard_violations: [{ code: 'X' }] })]),
      ),
    ).toBeNull();
  });

  it('🔒 approval_ready 가 불리언이 아니면 렌더를 거부한다', () => {
    expect(parseScheduleBoard(scheduleEnvelope([draft({ approval_ready: 'yes' })]))).toBeNull();
    expect(parseScheduleBoard(scheduleEnvelope([draft({ approval_ready: undefined })]))).toBeNull();
  });

  it('🔒 외부 실행이 0이 아니거나 프로토타입이면 렌더를 거부한다', () => {
    const bad = scheduleEnvelope([draft()]);
    expect(parseScheduleBoard({ data: { ...bad.data, external_effect_count: 1 } })).toBeNull();
    expect(parseScheduleBoard({ data: { ...bad.data, static_prototype: true } })).toBeNull();
  });

  it('공석은 부족 인원까지 보존한다', () => {
    const board = parseScheduleBoard(
      scheduleEnvelope([
        draft({
          uncovered_slots: [
            { start_at: '2026-08-20T09:00:00Z', end_at: '2026-08-20T13:00:00Z', role: '홀', shortfall: 2 },
          ],
        }),
      ]),
    );
    expect(board?.drafts[0].uncovered[0].shortfall).toBe(2);
    expect(board?.drafts[0].uncovered[0].role).toBe('홀');
  });
});

function dailyEnvelope(overrides: Record<string, unknown> = {}) {
  return {
    data: {
      business_date: '2026-08-16',
      tasks: [{ id: 't1', title: '원두 재고 확인', status: 'todo', assignee_id: 'staff-1' }],
      manual_checks: [{ id: 'm1', manual_id: '냉장고 온도', status: 'INVALID' }],
      owner_exceptions: [{ kind: 'staff_task_missing', source_ref: 'state:staff_tasks:t1' }],
      normal_summary: { completed_tasks: 4, on_time_attendance: 3 },
      ...overrides,
    },
  };
}

describe('parseChecklistBoard', () => {
  it('예외로 지목된 업무를 기한 초과로 표시한다', () => {
    const board = parseChecklistBoard(dailyEnvelope());
    expect(board?.tasks[0].overdue).toBe(true);
    expect(board?.exceptionKinds).toEqual(['staff_task_missing']);
    expect(board?.completedTasks).toBe(4);
  });

  it('🔒 공허한 통과 방지 — 예외에 없는 업무는 기한 초과가 아니다', () => {
    const board = parseChecklistBoard(dailyEnvelope({ owner_exceptions: [] }));
    expect(board?.tasks[0].overdue).toBe(false);
  });

  it('🔒 판독 불가(INVALID)를 통과로 접지 않는다', () => {
    expect(judgmentLabel('INVALID')).toBe('재확인');
    expect(judgmentLabel('PASS')).toBe('통과');
    // FAIL 은 "안 했다"가 아니라 "했는데 기준 미달"이다 — 다른 사실이다.
    expect(judgmentLabel('FAIL')).toBe('미이행');
    expect(judgmentLabel('FAIL')).not.toBe(judgmentLabel('PASS'));
  });

  it('🔒 모르는 판정을 통과로 떨어뜨리지 않는다', () => {
    expect(judgmentLabel('SOMETHING_NEW')).toBe('확인 필요');
    expect(judgmentLabel('')).not.toBe('통과');
  });

  it('🔒 영업일이 없으면 렌더를 거부한다', () => {
    expect(parseChecklistBoard(dailyEnvelope({ business_date: undefined }))).toBeNull();
  });

  it('🔒 정상 요약이 없으면 렌더를 거부한다', () => {
    expect(parseChecklistBoard(dailyEnvelope({ normal_summary: undefined }))).toBeNull();
    expect(
      parseChecklistBoard(dailyEnvelope({ normal_summary: { completed_tasks: 1 } })),
    ).toBeNull();
  });
});

/**
 * 로드 판정 이음매 (PLAN_49 M4).
 *
 * 🔒 이 4줄이 "준비 중"과 "고장남"을 가른다. `server-only` 안에 있었을 때는 테스트가
 *    닿지 못해 **가장 중요한 분기가 무검증**이었다.
 */
describe('decideOpsLoad', () => {
  const parse = (value: unknown) => (value === 'good' ? { ok: true } : null);
  const gate = (value: unknown) =>
    value === 'gated' ? ('F03_SCHEDULE_CYCLES' as const) : undefined;

  it('정상 응답이 파싱되면 ok 다', () => {
    expect(decideOpsLoad(200, true, 'good', parse, gate)).toEqual({
      kind: 'ok',
      data: { ok: true },
    });
  });

  it('🔒 파싱 실패는 빈 화면이 아니라 비가용이다', () => {
    // 200 인데 못 읽은 것은 일시 장애다 — 서버가 형식을 고치면 열린다.
    expect(decideOpsLoad(200, true, 'garbage', parse, gate)).toEqual({
      kind: 'unavailable',
      reason: 'transient',
    });
  });

  it('🔒 503 + 게이트 신호일 때만 gated 다', () => {
    expect(decideOpsLoad(503, false, 'gated', parse, gate)).toEqual({
      kind: 'gated',
      flag: 'F03_SCHEDULE_CYCLES',
    });
  });

  it('🔒 게이트 신호 없는 503 은 비가용이다 (진짜 장애를 준비 중으로 위장하지 않는다)', () => {
    expect(decideOpsLoad(503, false, 'busy', parse, gate)).toEqual({
      kind: 'unavailable',
      reason: 'transient',
    });
  });

  it('🔒 503 이 아닌 오류는 게이트를 묻지도 않는다', () => {
    // 403·500 에 게이트 본문이 실려 와도 게이트로 읽지 않는다.
    expect(decideOpsLoad(403, false, 'gated', parse, gate)).toEqual({
      kind: 'unavailable',
      reason: 'denied',
    });
    expect(decideOpsLoad(500, false, 'gated', parse, gate)).toEqual({
      kind: 'unavailable',
      reason: 'transient',
    });
  });

  it('🔒 비가용을 한 덩어리로 접지 않는다 — 403 과 500 은 다른 다음 행동이다 [G2]', () => {
    // 🔴 접혀 있던 동안 403 에도 "잠시 후 다시 시도해 주세요" 가 붙었다. 그 재시도는
    //    영원히 성공하지 않는다. 상태별로 갈리는지 여기서 고정한다.
    const reasonOf = (status: number) => {
      const load = decideOpsLoad(status, false, 'busy', parse, gate);
      return load.kind === 'unavailable' ? load.reason : load.kind;
    };
    expect(reasonOf(401)).toBe('signed_out');
    expect(reasonOf(403)).toBe('denied');
    expect(reasonOf(404)).toBe('stale');
    expect(reasonOf(409)).toBe('conflict');
    expect(reasonOf(422)).toBe('invalid');
    expect(reasonOf(502)).toBe('transient');
  });
});

describe('근무 주기 (PLAN_54 C6 Phase 4)', () => {
  it('🔴 주기를 실제로 읽는다 — 개수만 세던 시절엔 초안을 만들 자리를 지목할 수 없었다', () => {
    const board = parseScheduleBoard(scheduleEnvelope([draft()], [
      cycle(),
      cycle({ id: 'c2', week_start: '2026-07-20', status: 'confirmed', current_draft_version: 3 }),
    ]));
    expect(board?.cycles.map((item) => item.id)).toEqual(['c1', 'c2']);
    expect(board?.cycles[1]).toEqual({
      id: 'c2',
      weekStart: '2026-07-20',
      status: 'confirmed',
      currentDraftVersion: 3,
      inputDeadline: null,
    });
    // 개수도 그대로 남는다 — 기존 소비자가 있다.
    expect(board?.cycleCount).toBe(2);
  });

  it('🔒 버전이 숫자가 아니면 렌더를 거부한다 — 0 으로 접으면 남의 초안을 덮어쓴다', () => {
    expect(parseScheduleBoard(scheduleEnvelope([draft()], [
      cycle({ current_draft_version: null }),
    ]))).toBeNull();
    expect(parseScheduleBoard(scheduleEnvelope([draft()], [
      cycle({ week_start: undefined }),
    ]))).toBeNull();
  });
});


it('현재 직원 응답 밖의 배정은 알아볼 수 있는 수정 이유로 표시한다', () => {
  const board = parseScheduleBoard(scheduleEnvelope([draft({ hard_violations: [{
    code: 'availability_outside_current_reply', detail: '직원이 현재 응답한 가능 시간에 포함되지 않는 배정입니다.',
    staff_id: 'staff-1', rule_ref: 'state:schedule_vacancy_artifacts:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  }] })]));
  expect(board?.drafts[0].confirmable).toBe(false);
  expect(board?.drafts[0].blockers[0].label).toBe('직원 응답 시간과 다른 배정');
  expect(board?.drafts[0].blockers[0].detail).toContain('직원이 현재 응답한 가능 시간');
  expect(board?.drafts[0].blockers[0].detail).not.toContain('state:schedule_vacancy_artifacts:');
});

describe('parseChecklistBoard - 사진 열람과 판정 사유 (P71-F016)', () => {
  it('봉투의 has_photo 와 judgment_note 를 그대로 옮긴다', () => {
    const board = parseChecklistBoard(
      dailyEnvelope({
        manual_checks: [
          {
            id: 'm-1',
            manual_id: '마감 사진',
            status: 'INVALID',
            submitted_by: 'staff-1',
            available_judgments: ['PASS', 'FAIL'],
            has_photo: true,
            judgment_note: '흐립니다',
          },
        ],
      }),
    );
    expect(board?.checks[0]).toMatchObject({ hasPhoto: true, judgmentNote: '흐립니다' });
  });

  it('필드가 없는 봉투는 사진 없음과 사유 없음으로 읽는다', () => {
    const board = parseChecklistBoard(
      dailyEnvelope({
        manual_checks: [{ id: 'm-1', manual_id: '마감 사진', status: 'received' }],
      }),
    );
    expect(board?.checks[0]).toMatchObject({ hasPhoto: false, judgmentNote: null });
  });
});
