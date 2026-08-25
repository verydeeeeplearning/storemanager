/**
 * 근무표 **매트릭스** — 배정을 직원 × 날짜로 접는다 (PLAN_55 Phase C4).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-25)
 *
 * 백엔드는 배정을 **온전히** 보내고 있었다 — `staff_id`·`start_at`·`end_at`·`role`·
 * `break_minutes` (`ScheduleAssignmentDTO`). 그런데 웹 파서가 그 배열을 받아
 * **`assignments.length` 하나만 남기고 전부 버렸다.** 그래서 근무표 화면이 점주에게
 * 말할 수 있는 것이 *"배정 27건"* 뿐이었다 — 누가 언제 일하는지가 이 화면의 전부인데.
 *
 * `읽는 곳 16, 쓰는 곳 0` 의 거울상이다: **쓰는 곳이 있는데 읽는 곳이 없었다.**
 *
 * ## 🔒 날짜는 서울 기준으로 접는다
 *
 * `start_at` 은 UTC ISO 다. `slice(0, 10)` 으로 자르면 **KST 00:00~09:00 근무가 전날
 * 칸으로 들어간다.** 새벽 마감조가 정확히 그 구간이다 — 그리고 낮에 확인하면 영원히
 * 정상으로 보인다. 이 레포는 그 결함을 여덟 자리에서 겪었다.
 *
 * 🔒 **의존 0 모듈.** 이 어휘를 쓰는 컴포넌트가 클라이언트일 수 있으므로 서버 전용
 *    의존을 끌고 오지 않는다.
 */

import { seoulDate } from '@/lib/business-date';

export type ScheduleAssignment = {
  readonly id: string;
  readonly staffId: string;
  /**
   * 사람 이름 (PLAN_56 Phase 7).
   *
   * 🔴 화면이 `staff_id` 를 그대로 그리고 있었다 — 점주는 `a7f3…` 를 보고 누구인지
   *    알 수 없다. 백엔드가 `staff` 를 조인해 채운다(쓰기에서는 받지 않는다).
   * ⚠️ 모르는 사람은 `null` 이다. id 로 채우면 화면이 그것을 이름으로 그린다.
   */
  readonly staffName?: string | null;
  /**
   * 연소자인가 (근로기준법 제69·70조).
   *
   * 🔒 화면이 이것을 **말해야** 한다 — 연소자는 야간·연장이 제한된다. 백엔드가
   *    위반을 계산해 주지만, 점주는 초안을 **짜기 전에** 알아야 안 짠다.
   */
  readonly isMinor?: boolean | null;
  readonly startAt: string;
  readonly endAt: string;
  readonly role: string | null;
  readonly breakMinutes: number;
};

export type MatrixCell = {
  readonly date: string;
  readonly shifts: readonly ScheduleAssignment[];
};

export type MatrixRow = {
  readonly staffId: string;
  /** 사람 이름. 없으면 `null` — 화면이 `staffId` 로 떨어진다. */
  readonly staffName: string | null;
  /** 연소자 여부. ⚠️ 모르면 `false` 가 아니라 `null` — 모름을 안전으로 읽지 않는다. */
  readonly isMinor: boolean | null;
  readonly cells: readonly MatrixCell[];
  /** 이 사람의 주간 근무 분 (휴게 제외). 🔒 못 읽은 근무는 세지 않는다. */
  readonly workedMinutes: number;
  /** 최장 연속 근무일. 자정을 넘는 근무는 **두 날**을 점유한다. */
  readonly consecutiveDays: number;
  /** 🔒 법정 한도(6일)를 **넘었을 때만** 참 — 한도와 같으면 아직 위반이 아니다. */
  readonly consecutiveWarning: boolean;
};

/** 날짜 열의 상태. 🔒 사람의 휴무(`off`)와 자리의 공석(`vacant`)은 다른 사실이다. */
export type DayCoverage = 'covered' | 'vacant';

/** 사람 × 날짜 한 칸. 🔒 공석은 여기 없다 — 그것은 자리의 사실이지 사람의 사실이 아니다. */
export type CellState = 'worked' | 'off';

/** 채워지지 않은 자리. `ops-deep` 의 `UncoveredSlot` 이 이 모양을 만족한다. */
export type MatrixVacancy = {
  readonly startAt: string;
  readonly endAt: string;
  readonly shortfall: number;
};

export type ScheduleMatrix = {
  /** 열 머리 — 서울 기준 `YYYY-MM-DD`, 오름차순. */
  readonly dates: readonly string[];
  readonly rows: readonly MatrixRow[];
  /** 날짜별 충원 상태. 🔒 `dates` 와 **같은 키 집합**을 갖는다. */
  readonly coverage: Readonly<Record<string, DayCoverage>>;
};

// ── 법정 상수 (PLAN_56 Phase 7) ──────────────────────────────────────────────
//
// 🔒 **여기서 새로 정하는 값이 아니다.** 정본은 백엔드
//    `src/domain/services/labor_constraints.py` 의 `LaborLimits` 다 —
//    `night_start_hour=22` · `night_end_hour=6`(제56조) · `max_consecutive_days=6`
//    (제55조 주휴일). 웹은 그 판정을 **표시**할 뿐이다.
//
// 🔴 숫자가 갈리면 화면과 백엔드가 서로 다른 법을 말한다. 이 레포는 같은 값이 "6군데
//    4이름 2타입" 으로 흩어진 것을 이미 겪었다(`[[timezone-boundary-defects]]`).
//    둘이 같은지는 **Python 센서**가 잰다 — TS 테스트는 `.py` 를 읽을 수 없다
//    (`[[sensor-cannot-reach-across-the-boundary]]`).
export const NIGHT_START_HOUR = 22;
export const NIGHT_END_HOUR = 6;
export const MAX_CONSECUTIVE_DAYS = 6;

const HOUR_MS = 3_600_000;
const DAY_MS = 24 * HOUR_MS;
/** KST 는 고정 UTC+9 다(서머타임 없음) — 벽시계로 옮기는 데 오프셋 하나면 충분하다. */
const KST_OFFSET_MS = 9 * HOUR_MS;

/** UTC ISO → **서울 벽시계**를 UTC 로 읽은 순간. 못 읽으면 `null`. */
function kstWallMs(iso: string): number | null {
  const at = new Date(iso).getTime();
  return Number.isNaN(at) ? null : at + KST_OFFSET_MS;
}

function kstMidnightMs(wallMs: number): number {
  return Math.floor(wallMs / DAY_MS) * DAY_MS;
}

/**
 * 교대가 야간시간대(서울 22:00~06:00)와 **한 순간이라도** 겹치는가.
 *
 * 🔒 자정 교차를 포함한다 — 마감조가 정확히 그 모양이고, 그것이 야간수당의 근거다.
 * ⚠️ 시작 날짜의 **전날 밴드**부터 본다. 서울 05:00 시작 근무는 *전날* 22:00 에 열린
 *    밴드에 걸린다 — 당일 밴드만 보면 새벽조가 통째로 빠진다.
 * ⚠️ 못 읽는 시각은 **야간이 아니라고** 답한다. 지어낸 야간수당은 지어낸 근무보다 나쁘다.
 */
export function touchesNight(shift: ScheduleAssignment): boolean {
  const from = kstWallMs(shift.startAt);
  const to = kstWallMs(shift.endAt);
  if (from === null || to === null || to <= from) return false;

  for (let day = kstMidnightMs(from) - DAY_MS; day <= kstMidnightMs(to); day += DAY_MS) {
    const bandStart = day + NIGHT_START_HOUR * HOUR_MS;
    const bandEnd = day + DAY_MS + NIGHT_END_HOUR * HOUR_MS;
    if (from < bandEnd && to > bandStart) return true;
  }
  return false;
}

/**
 * 교대가 **점유한** 서울 날짜들.
 *
 * 🔴 자정을 넘는 근무는 두 날을 점유한다. 시작일만 세면 연속근무가 끊겨 보이고,
 *    그러면 주휴일 미보장(제55조)이 화면에서 사라진다.
 * ⚠️ 끝이 정확히 자정이면 다음 날은 점유하지 않는다 — 1ms 앞을 본다.
 */
function occupiedDates(shift: ScheduleAssignment): string[] {
  const from = kstWallMs(shift.startAt);
  const to = kstWallMs(shift.endAt);
  if (from === null) return [];
  const last = to !== null && to > from ? to - 1 : from;

  const days: string[] = [];
  for (let day = kstMidnightMs(from); day <= kstMidnightMs(last); day += DAY_MS) {
    days.push(new Date(day).toISOString().slice(0, 10));
  }
  return days;
}

/** 정렬된 distinct 날짜에서 최장 연속 근무일 수. */
function longestRun(dates: readonly string[]): number {
  let best = 0;
  let run = 0;
  let previous: number | null = null;
  for (const date of [...new Set(dates)].sort()) {
    const at = new Date(`${date}T00:00:00Z`).getTime();
    run = previous !== null && at - previous === DAY_MS ? run + 1 : 1;
    previous = at;
    best = Math.max(best, run);
  }
  return best;
}

/** `2026-08-25T09:00:00Z` → `18:00` (서울). 못 읽으면 `null`. */
const SEOUL_HM = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Seoul',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

export function seoulTime(iso: string): string | null {
  const at = new Date(iso);
  return Number.isNaN(at.getTime()) ? null : SEOUL_HM.format(at);
}

/** `09:00–18:00` 한 줄. 시각을 못 읽으면 원문을 그대로 둔다 — 조용히 감추지 않는다. */
export function shiftLabel(shift: ScheduleAssignment): string {
  const from = seoulTime(shift.startAt);
  const to = seoulTime(shift.endAt);
  return from && to ? `${from}–${to}` : `${shift.startAt} → ${shift.endAt}`;
}

function minutesBetween(shift: ScheduleAssignment): number {
  const from = new Date(shift.startAt).getTime();
  const to = new Date(shift.endAt).getTime();
  if (Number.isNaN(from) || Number.isNaN(to) || to <= from) return 0;
  // 🔒 휴게는 근무가 아니다. 빼지 않으면 주간 합계가 실제보다 길어지고, 그 숫자로
  //    주 52시간을 판단하면 반대 방향으로 틀린다.
  return Math.max(0, Math.round((to - from) / 60000) - shift.breakMinutes);
}

/**
 * 배정 목록 → 직원 × 날짜 매트릭스.
 *
 * 🔒 **열은 실제로 근무가 있는 날만** 만든다. 주 7칸을 고정하면 배정이 화·수뿐인
 *    주에도 빈 칸 다섯이 생기고, 좁은 화면에서 그 다섯이 실제 근무를 밀어낸다.
 */
export function buildScheduleMatrix(
  assignments: readonly ScheduleAssignment[],
  vacancies: readonly MatrixVacancy[] = [],
): ScheduleMatrix {
  const workedDates = assignments
    .map((item) => seoulDate(new Date(item.startAt)))
    .filter((date) => date !== 'Invalid Date');
  // 🔴 **공석만 있는 날도 열이 된다** (PLAN_56 Phase 7). 근무가 있는 날만 열로 만들면
  //    아무도 배정되지 않은 날이 표에서 통째로 사라진다 — 화면은 정상으로 보이고
  //    점주는 그날 자리가 비었다는 사실을 영원히 모른다.
  const vacantDates = vacancies
    .map((slot) => seoulDate(new Date(slot.startAt)))
    .filter((date) => date !== 'Invalid Date');
  const dates = [...new Set([...workedDates, ...vacantDates])].sort();

  const vacant = new Set(vacantDates);
  const coverage: Record<string, DayCoverage> = {};
  for (const date of dates) coverage[date] = vacant.has(date) ? 'vacant' : 'covered';

  const byStaff = new Map<string, ScheduleAssignment[]>();
  for (const item of assignments) {
    const bucket = byStaff.get(item.staffId);
    if (bucket) bucket.push(item);
    else byStaff.set(item.staffId, [item]);
  }

  // 🔒 사람 순서는 **근무가 많은 순**이 아니다 — 주마다 순서가 바뀌면 점주가 같은
  //    자리에서 같은 사람을 찾지 못한다.
  // 🔴 그렇다고 id 순도 아니다 (PLAN_56 Phase 7 실측). 실 데이터의 `staff_id` 는
  //    **UUID** 라, id 순 정렬은 안정적이긴 해도 화면에서는 무작위로 보인다 —
  //    `박준호 · 이서연 · 정하늘 · 김도윤 · 최민지`. 안정성과 읽히는 순서는 양립한다.
  // ⚠️ 이름이 없는 사람은 뒤로 보낸다(id 순). 이름 옆에 UUID 를 섞어 두면 목록이
  //    한가운데서 끊겨 보인다.
  const collator = new Intl.Collator('ko-KR');
  const orderKey = new Map<string, string>();
  for (const [staffId, shifts] of byStaff) {
    const name = shifts.find((shift) => shift.staffName)?.staffName;
    orderKey.set(staffId, name ? `0${name}` : `1${staffId}`);
  }
  const rows: MatrixRow[] = [];
  for (const staffId of [...byStaff.keys()].sort((left, right) =>
    collator.compare(orderKey.get(left) ?? left, orderKey.get(right) ?? right),
  )) {
    const shifts = byStaff.get(staffId) ?? [];
    const consecutiveDays = longestRun(shifts.flatMap(occupiedDates));
    rows.push({
      staffId,
      // ⚠️ 배정마다 이름이 실리는데 같은 사람은 같은 이름이다 — 처음 읽은 것을 쓴다.
      //    없으면 `null` 이고 화면이 id 로 떨어진다(빈 문자열로 만들지 않는다:
      //    이름 없는 사람이 이름 있는 사람처럼 보인다).
      staffName: shifts.find((shift) => shift.staffName)?.staffName ?? null,
      // ⚠️ `?? null` 이다. `?? false` 로 접으면 **모른다**가 **연소자가 아니다**로
      //    바뀌고, 그 오독은 안전한 쪽이 아니라 위험한 쪽으로 틀린다.
      isMinor: shifts.find((shift) => shift.isMinor != null)?.isMinor ?? null,
      cells: dates.map((date) => ({
        date,
        shifts: shifts
          .filter((shift) => seoulDate(new Date(shift.startAt)) === date)
          .sort((left, right) => (left.startAt < right.startAt ? -1 : 1)),
      })),
      workedMinutes: shifts.reduce((sum, shift) => sum + minutesBetween(shift), 0),
      consecutiveDays,
      // 🔒 **넘었을 때만** 참이다. 한도(6일)와 같으면 아직 위반이 아니다 —
      //    `>=` 로 적으면 합법적인 6일 근무마다 화면이 빨개지고, 그러면 점주는
      //    이 표시를 무시하는 법을 배운다.
      consecutiveWarning: consecutiveDays > MAX_CONSECUTIVE_DAYS,
    });
  }

  return { dates, rows, coverage };
}

/**
 * 그 사람의 그 날은 근무인가 휴무인가.
 *
 * 🔒 **공석은 여기서 답하지 않는다.** 사람의 빈 칸은 *그 사람이 안 나오는 것*이고,
 *    자리의 공석은 *채울 사람이 없는 것*이다 — 같게 그리면 공석이 안 보인다.
 *    자리 쪽 답은 `matrix.coverage[date]` 다.
 * ⚠️ 표에 없는 사람·날짜는 `null` — `off` 로 떨어뜨리면 없는 사실을 지어낸다.
 */
export function cellState(
  matrix: ScheduleMatrix,
  staffId: string,
  date: string,
): CellState | null {
  const cell = matrix.rows.find((row) => row.staffId === staffId)
    ?.cells.find((item) => item.date === date);
  if (!cell) return null;
  return cell.shifts.length > 0 ? 'worked' : 'off';
}

/** 근무표 상단 KPI. 🔒 전부 매트릭스에서 파생된다 — 두 번째 출처를 만들지 않는다. */
export type MatrixTotals = {
  readonly staffCount: number;
  readonly totalMinutes: number;
  /** 야간 밴드에 걸친 **교대 건수**. */
  readonly nightShiftCount: number;
  /** 연속근무 한도를 넘긴 **사람 수**. 🔒 건수로 세면 한 사람이 여러 번 세어진다. */
  readonly consecutiveWarningCount: number;
  /** 공석이 있는 **날 수**. 🔒 건수가 아니다 — 한 날에 두 자리가 비어도 하루다. */
  readonly vacantDayCount: number;
};

export function matrixTotals(matrix: ScheduleMatrix): MatrixTotals {
  let nightShiftCount = 0;
  for (const row of matrix.rows) {
    for (const cell of row.cells) {
      for (const shift of cell.shifts) if (touchesNight(shift)) nightShiftCount += 1;
    }
  }
  return {
    staffCount: matrix.rows.length,
    totalMinutes: matrix.rows.reduce((sum, row) => sum + row.workedMinutes, 0),
    nightShiftCount,
    consecutiveWarningCount: matrix.rows.filter((row) => row.consecutiveWarning).length,
    vacantDayCount: Object.values(matrix.coverage).filter((state) => state === 'vacant').length,
  };
}

/**
 * 허브 카드용 **7칸 요약** (PLAN_56 Phase 7 항목 7.8).
 *
 * 🔒 **항상 7칸이다.** 근무가 있는 날만 만들면(전체 표의 규칙) 배정이 이틀뿐인 주는
 *    2칸짜리 줄이 되고, 그것은 *"이번 주가 이틀이다"* 로 읽힌다. 전체 표에서는 열을
 *    아끼는 것이 옳지만 **요약에서는 반대**다 — 요약의 값은 빈 칸에도 있다.
 * 🔒 세는 것은 **사람 수**지 교대 건수가 아니다. 한 사람이 하루 두 번 서도 한 명이다.
 */
export type WeekStripCell = {
  readonly date: string;
  readonly staffCount: number;
  /** 🔒 공석이 있으면 사람이 있어도 `vacant` — 채워졌다고 말하면 안 된다. */
  readonly state: 'covered' | 'vacant' | 'empty';
};

export function weekStrip(matrix: ScheduleMatrix, weekStart: string): readonly WeekStripCell[] {
  const start = new Date(`${weekStart}T00:00:00Z`).getTime();
  if (Number.isNaN(start)) return [];

  return Array.from({ length: 7 }, (_unused, offset) => {
    const date = new Date(start + offset * DAY_MS).toISOString().slice(0, 10);
    const staffCount = matrix.rows.filter((row) =>
      row.cells.some((cell) => cell.date === date && cell.shifts.length > 0),
    ).length;
    const vacant = matrix.coverage[date] === 'vacant';
    return {
      date,
      staffCount,
      state: vacant ? 'vacant' : staffCount > 0 ? 'covered' : 'empty',
    };
  });
}

/** `510` → `8시간 30분`. 0 이면 `null` — 화면이 대시로 떨어뜨린다. */
export function hoursLabel(minutes: number): string | null {
  if (minutes <= 0) return null;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours === 0) return `${rest}분`;
  return rest === 0 ? `${hours}시간` : `${hours}시간 ${rest}분`;
}

/** 요일 한 글자. 열 머리를 `2026-08-25` 로만 두면 무슨 요일인지 세어야 한다. */
const SEOUL_DOW = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', weekday: 'short' });

export function dayLabel(date: string): string {
  // 🔒 `YYYY-MM-DD` 를 `new Date` 에 넣으면 **UTC 자정**으로 읽힌다. 서울에서 그 순간은
  //    같은 날 09:00 이라 요일이 맞지만, 정오를 찍어 두면 어떤 시간대에서도 안 밀린다.
  const at = new Date(`${date}T12:00:00Z`);
  return Number.isNaN(at.getTime()) ? '' : SEOUL_DOW.format(at);
}
