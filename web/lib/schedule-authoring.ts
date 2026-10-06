import { koreaTimestamp } from '@/lib/attendance-history';
import { seoulDate, seoulToday } from '@/lib/business-date';
import { displayTime } from '@/lib/display-date';
import type { ScheduleCycleView } from '@/lib/ops-deep';

/**
 * 근무표 **작성**의 순수 판정 (PLAN_54 C6 Phase 4 · `F03`).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 점주 화면(`/ops/schedule`)은 초안을 **보기만** 했다. 주기를 만들 자리도, 초안을 만들
 * 자리도 없었다 — BFF 라우트 두 개(`POST /api/schedules/cycles`,
 * `.../cycles/{id}/drafts`)가 이미 있는데 소비자가 0건이었다.
 *
 * 그리고 그 공백은 **직원 쪽까지 막고 있었다.** 근무 가능 입력은 `planning` 주기가
 * 있어야 낼 수 있는데(C6 Phase 3), 주기를 만들 화면이 없으니 창이 영원히 비어 있었다.
 */

/**
 * 🔒 **도메인 상수의 미러**다 — 정본은 `src/domain/services/labor_constraints.py`
 *    의 `RULESET_VERSION` 이고 `test_contract_enum_label_parity` 가 둘을 함께 고정한다.
 *
 * ⚠️ 서버는 이 값을 **검증하지 않는다.** 받은 문자열을 그대로 저장한다. 그래서 제품
 *    경로가 이 상수만 보내는지를 그 센서가 대신 지킨다 — 여기서 매번 다른 문자열을
 *    지어내면 "무슨 규칙으로 평가했는가" 기록이 사실과 어긋난다.
 */
export const SCHEDULE_RULESET_VERSION = 'f03.labor-constraints.v1';

const HHMM = /^([01]\d|2[0-3]):([0-5]\d)$/;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * 주기를 만들 수 있는 주(월요일)들.
 *
 * 🔒 `schedule_cycles.week_start` 는 `isodow = 1` 을 **CHECK 로** 건다. 아무 날짜나 받는
 *    칸을 주면 사용자는 화요일을 고르고 422 를 본다 — 고를 수 있는 것만 보여 준다.
 */
export function selectableWeeks(now: Date, count = 4): readonly string[] {
  const today = seoulToday(now);
  if (!ISO_DATE.test(today)) return [];
  const anchor = Date.parse(`${today}T00:00:00Z`);
  const weekday = (new Date(anchor).getUTCDay() + 6) % 7;
  const monday = anchor - weekday * 86_400_000;
  return Array.from({ length: count }, (_, index) =>
    new Date(monday + index * 7 * 86_400_000).toISOString().slice(0, 10),
  );
}

/** 이미 주기가 있는 주는 다시 만들 수 없다 — `UNIQUE (tenant_id, store_id, week_start)`. */
export function weeksWithoutCycle(
  weeks: readonly string[],
  cycles: readonly ScheduleCycleView[],
): readonly string[] {
  const taken = new Set(cycles.map((cycle) => cycle.weekStart));
  return weeks.filter((week) => !taken.has(week));
}

export type CycleBody = {
  readonly store_id: string;
  readonly week_start: string;
  readonly timezone: string;
  readonly idempotency_key: string;
};

export function cycleBody(input: {
  storeId: string;
  weekStart: string;
  idempotencyKey: string;
}): CycleBody | null {
  if (!ISO_DATE.test(input.weekStart)) return null;
  return {
    store_id: input.storeId,
    week_start: input.weekStart,
    // 🔒 매장 시간대를 고르게 하지 않는다. 이 제품은 한국 자영업자용이고, 고르게 하면
    //    잘못 고른 매장의 근무표가 하루 종일 어긋난 채로 확정된다.
    timezone: 'Asia/Seoul',
    idempotency_key: input.idempotencyKey,
  };
}

export type AssignmentDraft = {
  /** 화면 안에서만 쓰는 행 식별자. 그대로 `assignment_id` 가 된다. */
  readonly key: string;
  readonly staffId: string;
  readonly date: string;
  readonly from: string;
  readonly to: string;
  readonly breakMinutes: string;

  readonly role?: string | null;};

export function emptyAssignment(key: string, date: string): AssignmentDraft {
  return { key, staffId: '', date, from: '09:00', to: '18:00', breakMinutes: '60' };
}

/**
 * 제출 전에 화면이 막아야 하는 것들. 빈 배열이면 제출 가능.
 *
 * 🔒 상류 검증을 **앞당기는 것이지 대신하는 것이 아니다.** 근로기준법 위반 판정은
 *    서버의 `check_labor_constraints` 가 소유한다 — 여기서 흉내 내면 두 판정이 서로
 *    다른 말을 하기 시작한다. 여기서 보는 것은 **형식**뿐이다.
 */
export function assignmentIssues(rows: readonly AssignmentDraft[]): readonly string[] {
  const issues: string[] = [];
  if (rows.length === 0) {
    // 상류 `contains_a_proposal` 이 같은 것을 막는다 — 다 채운 뒤 422 를 보지 않게 앞당긴다.
    issues.push('배정을 한 줄 이상 넣어 주세요.');
  }
  for (const row of rows) {
    const where = `${row.date}`;
    if (!row.staffId) issues.push(`${where}: 누구를 배정할지 골라 주세요.`);
    if (!HHMM.test(row.from) || !HHMM.test(row.to)) {
      issues.push(`${where}: 시각을 24시간 형식(예: 09:30)으로 적어 주세요.`);
      continue;
    }
    // 🔒 자정을 넘기는 근무는 **여기서 만들 수 없다.** 만들 수 있게 하려면 "다음 날"
    //    을 명시하는 칸이 필요하고, 그것 없이 자동으로 넘기면 23시간짜리 근무가
    //    조용히 생긴다 — 그리고 그건 급여로 이어진다(근태 정정이 같은 이유로 막는다).
    if (row.to <= row.from) issues.push(`${where}: 끝나는 시각이 시작보다 빠릅니다.`);
    const breakMinutes = Number(row.breakMinutes);
    if (!Number.isInteger(breakMinutes) || breakMinutes < 0 || breakMinutes > 1440) {
      issues.push(`${where}: 휴게 시간은 0분에서 1440분 사이의 정수로 적어 주세요.`);
    }
  }
  const seen = new Set<string>();
  for (const row of rows) {
    // 상류는 `assignment_id` 중복을 거절한다. 화면이 키를 만드므로 보통은 안 겹치지만,
    // 겹치면 원인이 전혀 안 보이는 422 가 된다.
    if (seen.has(row.key)) issues.push('같은 배정이 두 번 들어 있습니다.');
    seen.add(row.key);
  }
  return issues;
}

export type DraftBody = {
  readonly expected_version: number;
  readonly assignments: readonly {
    assignment_id: string;
    staff_id: string;
    role?: string | null;
    start_at: string;
    end_at: string;
    break_minutes: number;
    availability_basis: 'missing';
  }[];
  readonly uncovered_slots: readonly never[];
  readonly soft_tradeoffs: readonly string[];
  readonly ruleset_version: string;
  readonly idempotency_key: string;
};

/**
 * BFF(`featureMutation('schedule-draft')`)와 백엔드가 함께 받는 정확한 본문.
 *
 * 🔒 `availability_basis` 는 **항상 `missing`** 으로 보낸다. 서버가 그 직원의 최신 제출을
 *    찾아 `employee_submission` 으로 **올려 주고** 근거 참조까지 붙인다. 화면이 직접
 *    `employee_submission` 을 주장하면, 제출이 없을 때 상류가 422 로 막는다 — 즉 화면이
 *    맞힐 수 없는 것을 주장하는 꼴이다.
 */
export function draftBody(input: {
  rows: readonly AssignmentDraft[];
  expectedVersion: number;
  idempotencyKey: string;
}): DraftBody | null {
  if (assignmentIssues(input.rows).length > 0) return null;
  const assignments: DraftBody['assignments'][number][] = [];
  for (const row of input.rows) {
    const start = koreaTimestamp(row.date, row.from);
    const end = koreaTimestamp(row.date, row.to);
    if (!start || !end) return null;
    assignments.push({
      assignment_id: row.key,
      staff_id: row.staffId,
      ...(row.role !== undefined ? { role: row.role } : {}),
      start_at: start,
      end_at: end,
      break_minutes: Number(row.breakMinutes),
      availability_basis: 'missing',
    });
  }
  return {
    expected_version: input.expectedVersion,
    assignments,
    // ⚠️ 공석(`uncovered_slots`)을 이 화면에서 **선언하지 않는다.** 무엇이 공석인지는
    //    수요(필요 인원)를 알아야 판단할 수 있는데 그 입력이 아직 없다. 빈 목록을 보내는
    //    것은 "공석 없음" 주장이 아니라 "이 초안이 공석을 다루지 않는다" 는 사실이다.
    uncovered_slots: [],
    soft_tradeoffs: [],
    ruleset_version: SCHEDULE_RULESET_VERSION,
    idempotency_key: input.idempotencyKey,
  };
}

export type AuthoringOutcome =
  | { kind: 'ok'; message: string }
  | { kind: 'stale'; message: string }
  | { kind: 'exists'; message: string }
  | { kind: 'denied'; message: string }
  | { kind: 'failed'; message: string };

/**
 * 🔒 **409 는 두 가지다.** 주기 만들기에서는 *"그 주는 이미 있다"*, 초안 만들기에서는
 *    *"그 사이 바뀌었다"* — 사용자가 할 행동이 서로 다르다(전자는 그 주기를 쓰면 되고,
 *    후자는 다시 불러와야 한다). 뭉치면 둘 중 하나는 반드시 틀린 안내가 된다.
 */
export function authoringOutcome(
  status: number,
  what: 'cycle' | 'draft',
): AuthoringOutcome {
  if (status >= 200 && status < 300) {
    return {
      kind: 'ok',
      message: what === 'cycle'
        ? '근무 주기를 만들었습니다. 이제 직원이 근무 가능 입력을 낼 수 있습니다.'
        : '초안을 만들었습니다. 확정을 막는 것이 있는지 아래에서 확인해 주세요.',
    };
  }
  if (status === 409) {
    return what === 'cycle'
      ? { kind: 'exists', message: '그 주의 근무 주기는 이미 있습니다. 아래 목록에서 쓰세요.' }
      : { kind: 'stale', message: '그 사이 초안이 바뀌었습니다. 새로 고친 뒤 다시 만들어 주세요.' };
  }
  if (status === 403) {
    return { kind: 'denied', message: '근무표를 만들 권한이 없습니다.' };
  }
  return { kind: 'failed', message: '보내지 못했습니다. 입력을 확인한 뒤 다시 시도해 주세요.' };
}


/** Strictly load this store/cycle/version; malformed history cannot become an empty replacement. */
export function revisionAssignments(payload: unknown, cycle: ScheduleCycleView, storeId: string): readonly AssignmentDraft[] | null {
  const object = (v: unknown): Record<string, unknown> | null => typeof v === 'object' && v !== null && !Array.isArray(v)
    ? v as Record<string, unknown> : null;
  const data = object(object(payload)?.data), head = object(data?.cycle);
  if (!head || head.id !== cycle.id || head.store_id !== storeId || head.current_draft_version !== cycle.currentDraftVersion
    || (cycle.confirmedVersion !== undefined && head.confirmed_version !== cycle.confirmedVersion)
    || cycle.status === 'confirmed' && head.confirmed_version !== cycle.currentDraftVersion
    || !Array.isArray(data?.versions)) return null;
  const candidates = data.versions.map(object).filter((version) => version?.version === cycle.currentDraftVersion);
  if (candidates.length !== 1 || !candidates[0] || !Array.isArray(candidates[0].assignments)
    || !Array.isArray(candidates[0].uncovered_slots) || candidates[0].uncovered_slots.length !== 0) return null;
  const weekEnd = new Date(`${cycle.weekStart}T12:00:00Z`);
  if (!Number.isFinite(weekEnd.valueOf())) return null;
  weekEnd.setUTCDate(weekEnd.getUTCDate() + 7);
  const rows: AssignmentDraft[] = [], keys = new Set<string>();
  for (const raw of candidates[0].assignments) {
    const assignment = object(raw);
    if (!assignment || typeof assignment.assignment_id !== 'string' || !assignment.assignment_id
      || keys.has(assignment.assignment_id) || typeof assignment.staff_id !== 'string' || !assignment.staff_id
      || typeof assignment.start_at !== 'string' || typeof assignment.end_at !== 'string'
      || typeof assignment.break_minutes !== 'number' || !Number.isInteger(assignment.break_minutes)
      || assignment.break_minutes < 0 || assignment.role !== undefined && assignment.role !== null && typeof assignment.role !== 'string') return null;
    const start = new Date(assignment.start_at), end = new Date(assignment.end_at);
    if (!Number.isFinite(start.valueOf()) || !Number.isFinite(end.valueOf()) || start >= end || seoulDate(start) !== seoulDate(end)) return null;
    const day = seoulDate(start);
    if (day < cycle.weekStart || day >= seoulDate(weekEnd)) return null;
    const from = displayTime(start), to = displayTime(end); if (!from || !to) return null;
    keys.add(assignment.assignment_id);
    rows.push({key:assignment.assignment_id,staffId:assignment.staff_id,date:seoulDate(start),from,to,
      breakMinutes:String(assignment.break_minutes), ...(assignment.role !== undefined ? { role: assignment.role as string | null } : {})});
  }
  return rows.length > 0 && assignmentIssues(rows).length === 0 ? rows : null;
}
