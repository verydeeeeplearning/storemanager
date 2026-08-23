import { koreaTimestamp } from '@/lib/attendance-history';
import type { StaffAvailability } from '@/lib/staff-schedule';

/**
 * 직원 **근무 가능 입력**의 순수 판정 (PLAN_54 C6 Phase 3).
 *
 * ## 🔒 하루에 하나만 고른다
 *
 * 상류는 `available_windows` 와 `unavailable_windows` 가 **겹치면 422** 다. 자유 구간을
 * 여러 개 그리게 하면 겹침을 화면이 막아야 하고, 못 막으면 사용자는 다 채운 뒤에 실패를
 * 본다. 하루에 하나씩 배타적으로 고르게 하면 겹침이 **구조적으로 불가능**하다.
 *
 * ⚠️ **선호·기피(`preferred_windows`·`avoid_windows`)는 아직 입력받지 않는다.** 계약에는
 *    있고 BFF 도 통과시키지만 화면이 없다 — 이 공백은 `availability-draft.test.ts` 가
 *    단언으로 등재한다. 없는 칸을 만들어 놓고 조용히 버리지 않는다.
 *
 * ## ⚠️ 마감은 잠금이 아니다
 *
 * `inputDeadline` 이 지나도 상류는 **받는다**(`put_availability` 에 시각 검사가 없다).
 * 화면이 그것을 잠그면 서버가 막는 것처럼 보인다. 그래서 여기서는 *"지났습니다"* 라고
 * 사실만 말하고 제출을 막지 않는다.
 */

export type DayChoice = 'unset' | 'available' | 'unavailable';

export type DayDraft = {
  readonly date: string;
  readonly choice: DayChoice;
  /** `HH:MM`. 하루 종일이면 `00:00`–`23:59`. */
  readonly from: string;
  readonly to: string;
};

const HHMM = /^([01]\d|2[0-3]):([0-5]\d)$/;
const ALL_DAY = { from: '00:00', to: '23:59' } as const;

export const DAY_CHOICE_LABEL: Record<DayChoice, string> = {
  unset: '미정',
  available: '가능',
  unavailable: '불가',
};

/** 주기 주간의 7일 (월요일 시작 — `schedule_cycles.week_start` 가 `isodow=1` 을 건다). */
export function weekDays(weekStart: string): readonly string[] {
  const anchor = Date.parse(`${weekStart}T00:00:00Z`);
  if (Number.isNaN(anchor)) return [];
  return Array.from({ length: 7 }, (_, index) =>
    new Date(anchor + index * 86_400_000).toISOString().slice(0, 10),
  );
}

function dayOf(iso: string): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Seoul',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date(iso));
}

function clockOf(iso: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Seoul',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(new Date(iso));
}

/**
 * 이미 낸 것을 폼으로 되돌린다.
 *
 * 🔴 이것이 없으면 직원은 매번 **처음부터 다시** 채워야 하고, 그 제출이 이전 것을
 *    통째로 덮어쓴다(PUT 은 전체 교체다). 그러면 CAS 가 지키려는 것이 사라진다.
 * ⚠️ 자정을 넘는 구간은 **시작한 날**로 접는다. 두 날에 걸쳐 그리면 이 폼의 "하루에
 *    하나" 전제가 깨진다 — 되돌린 값이 원본과 달라지는 것은 그때 화면이 말한다.
 */
export function draftFromSubmission(submission: StaffAvailability | null): readonly DayDraft[] {
  const days = weekDays(submission?.weekStart ?? '');
  const marks = new Map<string, DayDraft>();
  for (const [choice, list] of [
    ['available', submission?.available ?? []],
    ['unavailable', submission?.unavailable ?? []],
  ] as const) {
    for (const window of list) {
      const date = dayOf(window.startAt);
      if (!marks.has(date)) {
        marks.set(date, { date, choice, from: clockOf(window.startAt), to: clockOf(window.endAt) });
      }
    }
  }
  return days.map(
    (date) => marks.get(date) ?? { date, choice: 'unset' as const, ...ALL_DAY },
  );
}

export function emptyDraft(weekStart: string): readonly DayDraft[] {
  return weekDays(weekStart).map((date) => ({ date, choice: 'unset' as const, ...ALL_DAY }));
}

/**
 * 제출 전에 화면이 막아야 하는 것들. 빈 배열이면 제출 가능.
 *
 * 🔒 상류 검증을 **앞당기는 것이지 대신하는 것이 아니다.** 서버는 전부 다시 본다.
 *    여기서 막는 이유는 422 가 화면에 *"보내지 못했습니다"* 로만 보이기 때문이다.
 */
export function availabilityIssues(days: readonly DayDraft[]): readonly string[] {
  const issues: string[] = [];
  for (const day of days) {
    if (day.choice === 'unset') continue;
    if (!HHMM.test(day.from) || !HHMM.test(day.to)) {
      issues.push(`${day.date}: 시각을 24시간 형식(예: 09:30)으로 적어 주세요.`);
      continue;
    }
    if (day.to <= day.from) {
      issues.push(`${day.date}: 끝나는 시각이 시작보다 빠릅니다.`);
    }
  }
  // 🔒 **전부 미정이면 낼 것이 없다.** 빈 제출을 보내면 이전에 낸 것이 통째로 지워진다
  //    (PUT 은 전체 교체다) — "아무것도 안 함" 과 "다 지움" 은 정반대다.
  if (days.every((day) => day.choice === 'unset')) {
    issues.push('하루 이상 가능 또는 불가를 골라 주세요.');
  }
  return issues;
}

export type AvailabilityBody = {
  readonly expected_version: number;
  readonly available_windows: readonly { start_at: string; end_at: string }[];
  readonly unavailable_windows: readonly { start_at: string; end_at: string }[];
  readonly idempotency_key: string;
};

/**
 * BFF(`featureMutation('schedule-availability')`)와 백엔드가 함께 받는 정확한 본문.
 *
 * 🔒 **키 이름을 화면에서 손으로 적지 않는다.** 이 라우터는 `snake` 인데 바로 옆
 *    근태(`/v1/attendance/corrections`)는 `camel` 이다. 손으로 적으면 반드시 한 곳이
 *    틀리고, 틀린 곳은 422 로만 보인다.
 */
export function availabilityBody(input: {
  days: readonly DayDraft[];
  expectedVersion: number;
  idempotencyKey: string;
}): AvailabilityBody | null {
  if (availabilityIssues(input.days).length > 0) return null;
  const available: { start_at: string; end_at: string }[] = [];
  const unavailable: { start_at: string; end_at: string }[] = [];
  for (const day of input.days) {
    if (day.choice === 'unset') continue;
    const start = koreaTimestamp(day.date, day.from);
    const end = koreaTimestamp(day.date, day.to);
    if (!start || !end) return null;
    (day.choice === 'available' ? available : unavailable).push({ start_at: start, end_at: end });
  }
  return {
    expected_version: input.expectedVersion,
    available_windows: available,
    unavailable_windows: unavailable,
    idempotency_key: input.idempotencyKey,
  };
}

/**
 * 제출 응답을 사용자가 할 행동으로 번역한다.
 *
 * 🔒 **409 는 실패가 아니다.** 다른 기기에서 이미 냈거나 화면이 낡았다는 **사실**이고,
 *    직원이 할 일은 재시도가 아니라 **다시 불러오기**다. 그런데 BFF 기본 문구는
 *    *"잠시 후 다시"* 라 여기서 갈라 주지 않으면 될 때까지 다시 누른다.
 */
export type AvailabilityOutcome =
  | { kind: 'ok'; message: string }
  | { kind: 'stale'; message: string }
  | { kind: 'denied'; message: string }
  | { kind: 'failed'; message: string };

export function availabilityOutcome(status: number): AvailabilityOutcome {
  if (status >= 200 && status < 300) {
    return { kind: 'ok', message: '근무 가능 입력을 냈습니다. 근무표에 반영됩니다.' };
  }
  if (status === 409) {
    return {
      kind: 'stale',
      message: '이 입력은 그 사이 바뀌었습니다. 최신 상태를 불러온 뒤 다시 골라 주세요.',
    };
  }
  if (status === 403) {
    return { kind: 'denied', message: '이 매장의 근무 가능 입력을 낼 권한이 없습니다.' };
  }
  return { kind: 'failed', message: '입력을 보내지 못했습니다. 잠시 뒤 다시 시도해 주세요.' };
}
