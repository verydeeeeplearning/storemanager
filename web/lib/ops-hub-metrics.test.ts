import { describe, expect, it } from 'vitest';

import type { AttendanceExceptionsView } from '@/lib/labor-correction-types';
import type { ChecklistBoardView, OpsLoad, ScheduleBoardView } from '@/lib/ops-deep';
import {
  attendanceMetrics,
  checklistMetrics,
  completionRatio,
  ratioLabel,
  scheduleMetrics,
} from '@/lib/ops-hub-metrics';

/**
 * 운영 허브 실 지표 (PLAN_56 Phase 7 · 피드백 P5).
 *
 * 🔴 허브가 영역마다 *"N건"* 하나만 말했다. 그 아래 화면들은 이미 이행률·법정 제약·
 *    공석·급여 영향을 읽고 있었는데, 허브는 그것을 한 자도 옮기지 않았다.
 */

/** 사람이 고른 업무의 기본 모양 — 이 파일이 재는 지표는 배정 출처와 무관하다. */
const HAND = { overdue: false, assignmentOrigin: 'manual', assignmentBasis: null } as const;

const CHECKLIST: ChecklistBoardView = {
  businessDate: '2026-08-25',
  checks: [],
  tasks: [
    { ...HAND, id: 't1', title: '개점 점검', status: 'done', assigneeId: 's1' },
    { ...HAND, id: 't2', title: '냉장고 온도', status: 'done', assigneeId: 's1' },
    { ...HAND, id: 't3', title: '마감 청소', status: 'open', assigneeId: 's2', overdue: true },
  ],
  exceptionKinds: ['temperature_out_of_range'],
  completedTasks: 2,
  onTimeAttendance: 3,
  autoAssignedTasks: 0,
};

function scheduleBoard(overrides: Partial<ScheduleBoardView> = {}): ScheduleBoardView {
  return {
    drafts: [
      {
        id: 'd1',
        version: 2,
        assignmentCount: 27,
        assignments: [],
        uncovered: [
          { startAt: '2026-08-26T09:00:00+09:00', endAt: '2026-08-26T13:00:00+09:00', role: null, shortfall: 1 },
        ],
        blockers: [
          { kind: 'hard_violation', label: '주 52시간 초과', detail: '김민수 · 54시간' },
          { kind: 'blocking_input', label: '근무 가능 미입력', detail: '2명' },
        ],
        confirmable: false,
        estimatedLaborCostKrw: 1_085_600,
        laborCostMissingStaffCount: 0,
      },
    ],
    confirmedShiftCount: 0,
    cycleCount: 1,
    cycles: [],
    ...overrides,
  };
}

function exceptions(overrides: Partial<AttendanceExceptionsView> = {}): AttendanceExceptionsView {
  return {
    exceptions: [
      {
        recordRef: 'r1',
        workDate: '2026-08-24',
        staffId: 's1',
        type: 'late',
        factLine: '예정보다 12분 늦게 기록됐어요 · 확인이 필요해요',
        payrollImpact: true,
        correction: { id: 'c1', state: 'proposed', version: 1, approvalContract: 'A2' },
      },
      {
        recordRef: 'r2',
        workDate: '2026-08-24',
        staffId: 's2',
        type: 'sick_leave',
        factLine: '병가로 기록돼 있어요',
        payrollImpact: false,
        correction: null,
      },
    ],
    normalHiddenCount: 18,
    managerEnteredCount: null,
    ...overrides,
  };
}

const metricOf = (result: ReturnType<typeof checklistMetrics>, key: string) => {
  if (result.kind !== 'ok') throw new Error(`지표가 없다: ${result.kind}`);
  const found = result.metrics.find((metric) => metric.key === key);
  if (!found) throw new Error(`그런 지표가 없다: ${key}`);
  return found;
};

describe('completionRatio — 잰 것이 없으면 100%가 아니다', () => {
  it('🔴 분모가 0이면 `null` — "다 했다"로 읽히면 안 된다', () => {
    expect(completionRatio(0, 0)).toBeNull();
    expect(ratioLabel(null)).toBe('아직 없음');
  });

  it('완료 수를 총 수로 나눈다', () => {
    expect(completionRatio(2, 3)).toBeCloseTo(0.666_67, 4);
    expect(ratioLabel(completionRatio(2, 3))).toBe('67%');
  });

  it('🔒 0~1 밖으로 새지 않는다 — 상류가 이상해도 화면이 120%를 말하지 않는다', () => {
    expect(completionRatio(5, 3)).toBe(1);
    expect(completionRatio(-1, 3)).toBe(0);
  });
});

describe('checklistMetrics', () => {
  it('이행률·기한 지남·예외를 함께 낸다', () => {
    const result = checklistMetrics({ kind: 'ok', data: CHECKLIST });
    expect(metricOf(result, 'completion').value).toBe('67%');
    expect(metricOf(result, 'completion').detail).toBe('2/3건 완료');
    expect(metricOf(result, 'overdue').value).toBe('1건');
    expect(metricOf(result, 'exceptions').value).toBe('1종');
  });

  it('🔴 오늘 업무가 없으면 이행률이 "아직 없음" 이다 (100% 아님)', () => {
    const empty = { ...CHECKLIST, tasks: [], completedTasks: 0 };
    const result = checklistMetrics({ kind: 'ok', data: empty });
    expect(metricOf(result, 'completion').value).toBe('아직 없음');
    expect(metricOf(result, 'completion').detail).toBe('오늘 배정된 업무가 없습니다');
    // 🔒 잰 것이 없으면 좋다고도 나쁘다고도 하지 않는다.
    expect(metricOf(result, 'completion').tone).toBe('default');
  });
});

describe('scheduleMetrics', () => {
  it('🔴 법정 제약 위반만 따로 센다 — 입력 미비와 섞으면 할 일이 정반대가 된다', () => {
    // `blocking_input` 은 기다리면 풀리고 `hard_violation` 은 근무표를 고쳐야 풀린다.
    const result = scheduleMetrics({ kind: 'ok', data: scheduleBoard() });
    expect(metricOf(result, 'violations').value).toBe('1건 위반');
    expect(metricOf(result, 'violations').tone).toBe('urgent');
    expect(metricOf(result, 'uncovered').value).toBe('1칸');
  });

  it('위반이 없으면 "통과" 라고 말한다 — 0건은 숫자로 읽히지 않는다', () => {
    const clean = scheduleBoard({
      drafts: [{ ...scheduleBoard().drafts[0], blockers: [], uncovered: [] }],
    });
    const result = scheduleMetrics({ kind: 'ok', data: clean });
    expect(metricOf(result, 'violations').value).toBe('통과');
    expect(metricOf(result, 'violations').tone).toBe('up');
  });

  it('초안이 없으면 왜 비었는지 말한다', () => {
    const result = scheduleMetrics({ kind: 'ok', data: scheduleBoard({ drafts: [] }) });
    expect(metricOf(result, 'drafts').detail).toBe('아직 만든 초안이 없습니다');
  });
});

describe('attendanceMetrics', () => {
  it('🔴 급여에 닿는 건수를 따로 센다 — 12건 중 1건인지 12건인지가 할 일을 가른다', () => {
    const result = attendanceMetrics({ kind: 'ok', data: exceptions() });
    expect(metricOf(result, 'exceptions').value).toBe('2건');
    expect(metricOf(result, 'pending').value).toBe('1건');
    expect(metricOf(result, 'payroll').value).toBe('1건');
  });

  it('🔒 접힌 정상 기록 수를 말한다 — 침묵하면 근태가 없는 매장으로 보인다', () => {
    const result = attendanceMetrics({ kind: 'ok', data: exceptions() });
    expect(metricOf(result, 'exceptions').detail).toBe('정상 기록 18건은 접어 뒀습니다');
  });

  it('이미 반영된 정정은 대기로 세지 않는다', () => {
    const applied = exceptions({
      exceptions: [
        {
          ...exceptions().exceptions[0],
          correction: { id: 'c1', state: 'applied', version: 3, approvalContract: 'A2' },
        },
      ],
    });
    expect(metricOf(attendanceMetrics({ kind: 'ok', data: applied }), 'pending').value).toBe('0건');
  });
});

describe('🔒 한 영역의 상류 실패가 나머지를 죽이지 않는다', () => {
  it('상태를 그대로 물려준다 — 지어내지 않는다', () => {
    const gated: OpsLoad<ChecklistBoardView> = { kind: 'gated', flag: 'F02_OPERATION_SESSIONS' };
    expect(checklistMetrics(gated)).toEqual({ kind: 'gated', flag: 'F02_OPERATION_SESSIONS' });

    const denied: OpsLoad<ScheduleBoardView> = { kind: 'unavailable', reason: 'denied' };
    expect(scheduleMetrics(denied)).toEqual({ kind: 'unavailable', reason: 'denied' });
  });

  it('🔴 근태가 막혀도 체크리스트 지표는 그대로 나온다', () => {
    // 셋을 한 덩어리로 묶었다면 여기서 체크리스트까지 사라졌을 것이고,
    // 그 빈 화면은 **오류가 아니라 정상처럼 보인다**.
    const checklist = checklistMetrics({ kind: 'ok', data: CHECKLIST });
    const attendance = attendanceMetrics({ kind: 'unavailable', reason: 'denied' });
    expect(checklist.kind).toBe('ok');
    expect(attendance.kind).toBe('unavailable');
  });
});
