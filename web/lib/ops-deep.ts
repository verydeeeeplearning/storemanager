/**
 * 심화 승인 표면의 로드 결과와 투영 (PLAN_49 M4 · 데모 `W-SCHED`·`W-CHK`).
 *
 * 🔒 **"못 불러왔다"와 "아직 안 열렸다"는 다른 사실이다.** 둘을 하나로 접으면 준비 중인
 *    기능이 장애로 보이고, 점주는 열리지 않을 새로고침을 반복한다. 그래서 로드 결과는
 *    2상태가 아니라 **3상태**다.
 *
 * 🔒 **모르면 잠근다.** 파싱이 한 조각이라도 실패하면 `null` 이고, 화면은 숫자를 지어내는
 *    대신 비가용으로 떨어진다. 특히 `confirmable` 은 확신할 때만 참이다.
 */

import { classifyFailure, type FailureKind } from '@/lib/error-surface';
import type { Plan40Flag } from '@/lib/feature-flags';

export type OpsLoad<T> =
  | { kind: 'ok'; data: T }
  | { kind: 'gated'; flag: Plan40Flag | null }
  /**
   * 🔴 `reason` 이 없던 동안 이 상태는 **401·403·404·409·422·5xx 를 전부 하나로** 접었고,
   *    화면은 그 하나에 *"잠시 후 다시 시도해 주세요"* 를 붙였다 — 403 에도, 401 에도.
   *    다시 시도해서 열리지 않는 실패에 재시도를 권하면 사용자는 헛수고한다(`G2`).
   */
  | { kind: 'unavailable'; reason: FailureKind };

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function array(value: unknown): Record<string, unknown>[] | null {
  return Array.isArray(value) && value.every(record) ? value : null;
}

function string(value: unknown): string | null {
  return typeof value === 'string' && value ? value : null;
}

function integer(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) ? value : null;
}

function stringList(value: unknown): string[] | null {
  return Array.isArray(value) && value.every((item) => typeof item === 'string')
    ? (value as string[])
    : null;
}

/**
 * HTTP 결과 → 3상태 판정. **로더에서 떼어 낸 이유는 이 판정이 이음매이기 때문이다** —
 * `server-only` 안에 두면 테스트가 닿지 않고, 가장 중요한 분기가 무검증으로 남는다.
 *
 * 🔒 503 이라고 전부 게이트가 아니다. 본문의 명시 신호만 게이트로 읽는다.
 * 🔒 파싱 실패는 **빈 화면이 아니라 비가용**이다. 빈 배열로 그리면 "할 일이 없다"가 된다.
 */
export function decideOpsLoad<T>(
  status: number,
  ok: boolean,
  payload: unknown,
  parse: (value: unknown) => T | null,
  gateOf: (value: unknown) => Plan40Flag | null | undefined,
): OpsLoad<T> {
  if (!ok) {
    const flag = status === 503 ? gateOf(payload) : undefined;
    return flag === undefined
      ? { kind: 'unavailable', reason: classifyFailure(status) }
      : { kind: 'gated', flag };
  }
  const data = parse(payload);
  // 🔒 200 인데 못 읽은 것은 **일시 장애**로 본다. 서버가 형식을 고치면 열리므로 영구
  //    차단으로 접으면 될 일을 포기하게 만든다(BFF 도 같은 판단이다 —
  //    `manager_upstream_invalid_response` 는 `retryable:true`).
  return data === null ? { kind: 'unavailable', reason: 'transient' } : { kind: 'ok', data };
}

/** 서울 기준 오늘 (`YYYY-MM-DD`). */
export function seoulToday(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(now);
}

/**
 * 오늘 기준 `days` 일 범위 (양수=앞으로, 음수=뒤로).
 *
 * 🔒 **서울 기준으로 잡는다.** UTC 로 자르면 한국 자정~09시 사이에 하루 전 날짜가 되고,
 *    그 시간대에 조회한 근무표는 조용히 하루씩 밀린다 — 화면은 아무 오류도 내지 않는다.
 */
export function dayRange(days: number, now: Date = new Date()): { from: string; to: string } {
  const today = seoulToday(now);
  const shifted = new Date(`${today}T00:00:00Z`);
  shifted.setUTCDate(shifted.getUTCDate() + days);
  const other = shifted.toISOString().slice(0, 10);
  return days >= 0 ? { from: today, to: other } : { from: other, to: today };
}

/* ───────────────────────── W-SCHED · 근무표 확정 ───────────────────────── */

/**
 * 확정을 막는 사유. **사유 없이 막지 않고, 사유가 있는데 열지 않는다.**
 *
 * 데모 `W-SCHED` states: "법정 제약 검사(연속근무·휴게시간)는 자동(L1) · 위반 시 확정
 * 버튼 비활성" · "시스템이 자동으로 고치지 않아요".
 */
export type ScheduleBlocker = {
  kind: 'hard_violation' | 'blocking_input' | 'input_stale';
  label: string;
  detail: string;
};

export type UncoveredSlot = {
  startAt: string;
  endAt: string;
  role: string | null;
  shortfall: number;
};

export type ScheduleDraftView = {
  id: string;
  version: number;
  assignmentCount: number;
  uncovered: UncoveredSlot[];
  blockers: ScheduleBlocker[];
  /** 확정 요청을 낼 수 있는가. 🔒 차단 사유가 하나라도 있으면 항상 거짓이다. */
  confirmable: boolean;
};

/**
 * 근무 주기 (PLAN_54 C6 Phase 4).
 *
 * 🔴 읽기 모델은 `cycles` 를 **주고 있었는데** 이 파서가 개수만 세고 버렸다. 그래서
 *    점주 화면은 초안을 볼 수는 있어도 **어느 주기에 초안을 만들지** 지목할 수 없었다 —
 *    `POST /v1/schedules/cycles/{cycle_id}/drafts` 가 부를 수 없는 문이 된 이유다.
 *    직원 쪽에서도 똑같은 일이 있었다(C6 Phase 3).
 */
export type ScheduleCycleView = {
  id: string;
  weekStart: string;
  status: string;
  /** 다음 초안의 `expected_version` 에 **그대로** 넣는 값이다. */
  currentDraftVersion: number;
  inputDeadline: string | null;
};

/** 주기 상태 어휘 — 백엔드 `ScheduleCycleDTO.status` 와 같은 값이어야 한다. */
export const SCHEDULE_CYCLE_STATUS_LABEL: Record<string, string> = {
  planning: '입력 받는 중',
  draft_ready: '초안 검토 중',
  approval_required: '승인 대기',
  confirmed: '확정됨',
  cancelled: '취소됨',
};

export type ScheduleBoardView = {
  drafts: ScheduleDraftView[];
  confirmedShiftCount: number;
  cycleCount: number;
  cycles: ScheduleCycleView[];
};

/**
 * 근무표 하드 위반 어휘 (PLAN_54 C6 Phase 1).
 *
 * 🔴 화면이 **원문 코드를 그대로** 띄우고 있었다 — `법정 제약 위반 · weekly_hours_exceeded`.
 *    바로 위 주석이 *"무엇이 위반인지 말할 수 없으면 점주는 무엇을 고쳐야 하는지 알 수
 *    없다"* 고 적어 놓고, 정작 무엇인지는 영문 은어로 말하고 있었다.
 *
 * ⚠️ 두 계약이 한 목록으로 합쳐진다 — `ConstraintCode`(법정 제약 5종)와
 *    `ConflictCode`(배치 충돌 2종). `insufficient_break` 는 **양쪽에 다 있어** 합집합은
 *    6종이다. 한쪽만 보고 표를 만들면 나머지가 영문으로 샌다.
 *    `test_contract_enum_label_parity` 가 그 합집합을 강제한다.
 */
export const SCHEDULE_VIOLATION_LABEL: Record<string, string> = {
  weekly_hours_exceeded: '주간 근로시간 초과',
  insufficient_break: '휴게시간 부족',
  consecutive_days_exceeded: '연속근무일 초과',
  minor_night_work: '연소자 야간근로',
  minor_hours_exceeded: '연소자 근로시간 초과',
  double_booking: '근무 중복 배정',
};

function scheduleBlockers(draft: Record<string, unknown>): ScheduleBlocker[] | null {
  const violations = array(draft.hard_violations);
  const blockingInputs = stringList(draft.blocking_inputs);
  if (!violations || !blockingInputs) return null;

  const blockers: ScheduleBlocker[] = [];
  for (const violation of violations) {
    const code = string(violation.code);
    const detail = string(violation.detail);
    const staffId = string(violation.staff_id);
    // 🔒 무엇이 위반인지 말할 수 없으면 이 초안 전체를 렌더하지 않는다 —
    //    "위반 1건"만 띄우면 점주는 무엇을 고쳐야 하는지 알 수 없다.
    if (!code || !detail || !staffId) return null;
    // 🔴 **조문을 버리고 있었다.** 백엔드는 `rule_ref` 에 "근로기준법 제54조(휴게)" 를
    //    실어 보내는데 화면이 읽지 않았다. 점주가 가장 알고 싶은 것 — *왜 못 하나* —
    //    에 답하는 것이 정확히 그 값이다. 충돌(`ConflictCode`)에는 조문이 없어 `null`
    //    이므로, 없을 때 빈 자리를 만들지 않는다.
    const ruleRef = string(violation.rule_ref);
    blockers.push({
      kind: 'hard_violation',
      label: SCHEDULE_VIOLATION_LABEL[code] ?? code,
      detail: ruleRef ? `${staffId} — ${detail} · ${ruleRef}` : `${staffId} — ${detail}`,
    });
  }
  for (const input of blockingInputs) {
    blockers.push({ kind: 'blocking_input', label: '입력 대기', detail: input });
  }
  if (draft.input_stale === true) {
    blockers.push({
      kind: 'input_stale',
      label: '입력이 바뀌었습니다',
      detail: '초안을 만든 뒤 근무 가능 입력이 갱신되었습니다 — 다시 만들어야 합니다.',
    });
  }
  return blockers;
}

export function parseScheduleBoard(value: unknown): ScheduleBoardView | null {
  if (!record(value) || !record(value.data)) return null;
  const data = value.data;
  // 정직성 가드: 이 표면은 외부 실행이 0이고 프로토타입이 아니어야 한다
  // (`live-feature-types.ts` 의 schedule 분기와 같은 계약).
  if (data.external_effect_count !== 0 || data.static_prototype !== false) return null;

  const drafts = array(data.current_drafts);
  const shifts = array(data.confirmed_shifts);
  const cycles = array(data.cycles);
  if (!drafts || !shifts || !cycles) return null;

  const projected: ScheduleDraftView[] = [];
  for (const draft of drafts) {
    const id = string(draft.id);
    const version = integer(draft.version);
    const assignments = array(draft.assignments);
    const uncoveredRows = array(draft.uncovered_slots);
    const blockers = scheduleBlockers(draft);
    // 🔒 `approval_ready` 가 불리언이 아니면 렌더를 거부한다. 없는 값을 거짓으로
    //    떨어뜨리면 "확정 불가"가 근거 없이 표시되고, 참으로 떨어뜨리면 더 나쁘다.
    if (
      !id
      || version === null
      || !assignments
      || !uncoveredRows
      || !blockers
      || typeof draft.approval_ready !== 'boolean'
    ) {
      return null;
    }

    const uncovered: UncoveredSlot[] = [];
    for (const slot of uncoveredRows) {
      const startAt = string(slot.start_at);
      const endAt = string(slot.end_at);
      const shortfall = integer(slot.shortfall);
      if (!startAt || !endAt || shortfall === null) return null;
      uncovered.push({ startAt, endAt, role: string(slot.role), shortfall });
    }

    projected.push({
      id,
      version,
      assignmentCount: assignments.length,
      uncovered,
      blockers,
      // 🔒 서버의 `approval_ready` **와** 차단 사유 없음을 **둘 다** 요구한다.
      //    둘 중 하나만 보면 한쪽이 틀렸을 때 확정 버튼이 열린다.
      confirmable: draft.approval_ready === true && blockers.length === 0,
    });
  }

  const projectedCycles: ScheduleCycleView[] = [];
  for (const cycle of cycles) {
    const id = string(cycle.id);
    const weekStart = string(cycle.week_start);
    const status = string(cycle.status);
    const currentDraftVersion = integer(cycle.current_draft_version);
    // 🔒 버전이 숫자가 아니면 **그 주기를 버린다.** 0 으로 접으면 다음 초안이 남의
    //    버전을 덮어쓰고, CAS 가 지키려는 것이 사라진다.
    if (!id || !weekStart || !status || currentDraftVersion === null) return null;
    projectedCycles.push({
      id,
      weekStart,
      status,
      currentDraftVersion,
      inputDeadline: string(cycle.input_deadline),
    });
  }

  return {
    drafts: projected,
    confirmedShiftCount: shifts.length,
    cycleCount: cycles.length,
    cycles: projectedCycles,
  };
}

/* ─────────────────── W-CHK · 체크리스트 예외·판정 현황 ─────────────────── */

/**
 * 판정 어휘 (데모 `W-CHK` states: "화면별 임의 문구 금지").
 *
 * ⚠️ 데모는 판정을 **3종**(통과/재확인/미완료)으로 적었지만, 백엔드는 다른 두 축을 준다:
 *    체크 판정 `CheckStatus`(PASS·FAIL·INVALID)와 업무 기한 초과(`staff_task_missing`).
 *    이 둘을 3칸에 욱여넣으면 **FAIL(이행했으나 기준 미달, 예: 냉장고 온도 초과)이
 *    "미완료"(아직 안 함)로 읽힌다** — 식품 안전 항목에서 이건 다른 사실이다.
 *    그래서 4개 어휘를 쓰되, 화면마다 다시 짓지 않도록 여기 한 곳에서만 정의한다.
 */
export const CHECK_JUDGMENT_LABEL = {
  PASS: '통과',
  INVALID: '재확인',
  FAIL: '미이행',
} as const;

export type ChecklistJudgment = keyof typeof CHECK_JUDGMENT_LABEL;

export function judgmentLabel(status: string): string {
  return status in CHECK_JUDGMENT_LABEL
    ? CHECK_JUDGMENT_LABEL[status as ChecklistJudgment]
    : // 🔒 모르는 판정을 "통과"로 떨어뜨리지 않는다.
      '확인 필요';
}

export type ChecklistCheck = {
  id: string;
  manualId: string | null;
  status: string;
  judgment: string;
  submittedBy: string | null;
};

export type ChecklistTask = {
  id: string;
  title: string;
  status: string;
  assigneeId: string | null;
  overdue: boolean;
};

export type ChecklistBoardView = {
  businessDate: string;
  checks: ChecklistCheck[];
  tasks: ChecklistTask[];
  /**
   * 서버가 센 예외 kind 별 건수. 🔒 화면에서 다시 세지 않는다 — 두 곳에서 세면
   * 언젠가 어긋나고, 어긋난 쪽이 맞는지 알 방법이 없다.
   */
  exceptionKinds: string[];
  completedTasks: number;
  onTimeAttendance: number;
};

export function parseChecklistBoard(value: unknown): ChecklistBoardView | null {
  if (!record(value) || !record(value.data)) return null;
  const data = value.data;
  const businessDate = string(data.business_date);
  const taskRows = array(data.tasks);
  const checkRows = array(data.manual_checks);
  const exceptionRows = array(data.owner_exceptions);
  const summary = record(data.normal_summary) ? data.normal_summary : null;
  // 🔒 날짜 없는 체크리스트는 의미가 없다 — 어느 날 것인지 모르면 이행률이 거짓이 된다.
  if (!businessDate || !taskRows || !checkRows || !exceptionRows || !summary) return null;

  const overdueTaskIds = new Set(
    exceptionRows
      .filter((row) => row.kind === 'staff_task_missing')
      .map((row) => string(row.source_ref)?.replace('state:staff_tasks:', '') ?? ''),
  );

  const tasks: ChecklistTask[] = [];
  for (const row of taskRows) {
    const id = string(row.id);
    const title = string(row.title);
    const status = string(row.status);
    if (!id || !title || !status) return null;
    tasks.push({
      id,
      title,
      status,
      assigneeId: string(row.assignee_id),
      overdue: overdueTaskIds.has(id),
    });
  }

  const checks: ChecklistCheck[] = [];
  for (const row of checkRows) {
    const id = string(row.id);
    const status = string(row.status);
    if (!id || !status) return null;
    checks.push({
      id,
      manualId: string(row.manual_id),
      status,
      judgment: judgmentLabel(status),
      submittedBy: string(row.submitted_by),
    });
  }

  const kinds: string[] = [];
  for (const row of exceptionRows) {
    const kind = string(row.kind);
    if (!kind) return null;
    kinds.push(kind);
  }

  const completedTasks = integer(summary.completed_tasks);
  const onTimeAttendance = integer(summary.on_time_attendance);
  if (completedTasks === null || onTimeAttendance === null) return null;

  return {
    businessDate,
    checks,
    tasks,
    exceptionKinds: kinds,
    completedTasks,
    onTimeAttendance,
  };
}
