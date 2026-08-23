/**
 * `F3` 직원 근무표 — 순수 판정 (`SPEC_화면_배선` §0.1 · 결정 D-E).
 *
 * 🔒 **초안을 그리지 않는다.** 백엔드가 애초에 주지 않는다 — `cycle_state` 세 값이
 *    화면 문구를 정한다. 그것이 이 기능의 설계다: 초안에 섞인 타인 `staff_id`·후보
 *    순위·공정성 심사를 감추면서 *"다음 주 근무 언제 나와요?"* 를 푼다.
 */

export type CycleState = 'published' | 'in_progress' | 'none';

export type StaffShift = {
  readonly shiftId: string;
  readonly startAt: string;
  readonly endAt: string;
  readonly breakMinutes: number;
  readonly role: string | null;
};

export type StaffVacancy = {
  readonly vacancyId: string;
  readonly startAt: string;
  readonly endAt: string;
};

export type AvailabilityWindow = {
  readonly startAt: string;
  readonly endAt: string;
};

/**
 * 직원이 **지금 근무 가능 입력을 낼 수 있는 창** (PLAN_54 C6 Phase 3).
 *
 * 🔴 이 블록이 없어서 `PUT …/availability/me` 는 부를 수 없는 문이었다 — 경로의
 *    `cycleId` 와 CAS `version` 을 직원에게 알려 주는 읽기가 한 곳도 없었다.
 * 🔒 `version` 은 **그대로** `expected_version` 에 넣는다. 낸 적이 없으면 0 이다.
 * ⚠️ `inputDeadline` 은 **안내**다 — 상류가 이 시각을 강제하지 않는다. 화면이 잠금으로
 *    그리면 서버가 막는 것처럼 보이는데, 실제로는 지나서도 받는다.
 */
export type StaffAvailability = {
  readonly cycleId: string;
  readonly weekStart: string;
  readonly timezone: string;
  readonly inputDeadline: string | null;
  readonly version: number;
  readonly available: readonly AvailabilityWindow[];
  readonly unavailable: readonly AvailabilityWindow[];
};

export type StaffSchedule = {
  readonly cycleState: CycleState;
  readonly shifts: readonly StaffShift[];
  readonly vacancies: readonly StaffVacancy[];
  readonly availability: readonly StaffAvailability[];
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value ? value : null;
}

const STATES = new Set<string>(['published', 'in_progress', 'none']);

/**
 * 응답 → 근무표.
 *
 * 🔒 **모르는 모양은 `null`** 이다(빈 근무표가 아니다). 빈 근무표로 접으면 파싱 실패가
 *    *"이번 주는 근무가 없습니다"* 로 보이고, 직원이 **출근해야 할 날 안 나온다.**
 *    이 화면에서 가장 비싼 오해다.
 */
export function parseStaffSchedule(payload: unknown): StaffSchedule | null {
  const data = record(record(payload)?.data);
  if (!data) return null;
  const cycleState = text(data.cycle_state);
  if (!cycleState || !STATES.has(cycleState)) return null;
  if (!Array.isArray(data.shifts) || !Array.isArray(data.vacancies)) return null;

  const shifts: StaffShift[] = [];
  for (const raw of data.shifts) {
    const item = record(raw);
    const startAt = item && text(item.start_at);
    const endAt = item && text(item.end_at);
    const shiftId = item && text(item.shift_id);
    if (!item || !startAt || !endAt || !shiftId) continue;
    shifts.push({
      shiftId,
      startAt,
      endAt,
      breakMinutes: typeof item.break_minutes === 'number' ? item.break_minutes : 0,
      role: text(item.role),
    });
  }

  const vacancies: StaffVacancy[] = [];
  for (const raw of data.vacancies) {
    const item = record(raw);
    const vacancyId = item && text(item.vacancy_id);
    const startAt = item && text(item.shift_start_at);
    const endAt = item && text(item.shift_end_at);
    if (!item || !vacancyId || !startAt || !endAt) continue;
    vacancies.push({ vacancyId, startAt, endAt });
  }

  return {
    cycleState: cycleState as CycleState,
    shifts,
    vacancies,
    availability: parseAvailability(data.availability),
  };
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

function windows(value: unknown): AvailabilityWindow[] {
  if (!Array.isArray(value)) return [];
  const out: AvailabilityWindow[] = [];
  for (const raw of value) {
    const item = record(raw);
    const startAt = item && text(item.start_at);
    const endAt = item && text(item.end_at);
    if (startAt && endAt) out.push({ startAt, endAt });
  }
  return out;
}

/**
 * 🔒 **없으면 빈 목록이다 — `null` 이 아니다.** 위 근무표와 반대인 이유: 근무표를 못 읽은
 *    것은 "근무 없음" 으로 오해되면 결근이 되지만, 입력 창이 없는 것은 **정상 상태**다
 *    (이 주간에 입력을 받는 주기가 없다). 서로 다른 실패 비용에 서로 다른 기본값.
 */
function parseAvailability(value: unknown): readonly StaffAvailability[] {
  if (!Array.isArray(value)) return [];
  const out: StaffAvailability[] = [];
  for (const raw of value) {
    const item = record(raw);
    const cycleId = item && text(item.cycle_id);
    const weekStart = item && text(item.week_start);
    if (!item || !cycleId || !weekStart || !ISO_DATE.test(weekStart)) continue;
    // 🔒 버전이 숫자가 아니면 **버린다.** 0 으로 접으면 CAS 가 남의 제출을 덮어쓴다.
    if (typeof item.version !== 'number' || !Number.isInteger(item.version) || item.version < 0) {
      continue;
    }
    out.push({
      cycleId,
      weekStart,
      timezone: text(item.timezone) ?? 'Asia/Seoul',
      inputDeadline: text(item.input_deadline),
      version: item.version,
      available: windows(item.available_windows),
      unavailable: windows(item.unavailable_windows),
    });
  }
  return out;
}

/**
 * 근무표가 없을 때 **무엇을 말할지** — 세 경우가 서로 다르다.
 *
 * 🔴 셋을 한 문구로 접으면 전부에게 틀린 안내가 된다:
 * - `published` + 0건 = *"이번 주는 근무가 없다"* (사실)
 * - `in_progress` = *"아직 안 나왔다"* (기다리면 된다)
 * - `none` = *"시작도 안 했다"* (물어봐야 한다)
 */
export function emptyScheduleNotice(state: CycleState): string {
  switch (state) {
    case 'published':
      return '이 기간에 배정된 근무가 없습니다.';
    case 'in_progress':
      return '근무표를 만드는 중입니다. 확정되면 알려 드립니다.';
    default:
      return '이 기간의 근무표가 아직 시작되지 않았습니다. 점주나 매장 관리자에게 확인해 주세요.';
  }
}

/** KST 기준 주간 범위. 🔒 브라우저 시간대를 믿으면 경계 하루가 어긋난다. */
export function koreaWeek(today: Date): { readonly from: string; readonly to: string } {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Seoul',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(today);
  const [year, month, day] = parts.split('-').map(Number);
  // UTC 로 다뤄 서머타임·로컬 오프셋의 영향을 받지 않게 한다(한국은 DST 가 없지만
  // 브라우저는 어디서든 열릴 수 있다).
  const anchor = new Date(Date.UTC(year, month - 1, day));
  // 월요일 시작 — `schedule_cycles.week_start` 가 `isodow = 1` 을 CHECK 로 건다.
  const weekday = (anchor.getUTCDay() + 6) % 7;
  const monday = new Date(anchor.getTime() - weekday * 86_400_000);
  const sunday = new Date(monday.getTime() + 6 * 86_400_000);
  const iso = (value: Date) => value.toISOString().slice(0, 10);
  return { from: iso(monday), to: iso(sunday) };
}

export function shiftLabel(shift: StaffShift): string {
  const format = (value: string) =>
    new Intl.DateTimeFormat('ko-KR', {
      timeZone: 'Asia/Seoul',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(value));
  return `${format(shift.startAt)} – ${format(shift.endAt)}`;
}

export function dayLabel(value: string): string {
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    month: 'long',
    day: 'numeric',
    weekday: 'short',
  }).format(new Date(value));
}
