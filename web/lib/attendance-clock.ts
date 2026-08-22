/**
 * 직원 출퇴근 판정 (PLAN_49 직원 웹 표면 · 첫 슬라이스).
 *
 * 백엔드 계약(`src/infrastructure/api/operations.py`):
 * - `POST /v1/attendance/clock-in` · `POST /v1/attendance/clock-out` — **서버가 시각을 찍고**
 *   `identity.actor_id` 를 쓴다. 클라이언트가 직원 id 나 시각을 보내지 않는다.
 * - `GET /v1/attendance/today?storeId=…` → `{status, session:{state, …}}`.
 *   `state` 는 `not_clocked_in` · `clocked_in` · `clocked_out` 셋이다.
 *
 * 🔒 **`_CLOCK_ROLES = frozenset({"staff"})`** — 출퇴근은 **직원 전용**이다. 점주·매니저는
 *    403 을 받는다. 반대로 `POST /v1/attendance/sessions`(세션 전체 제출)는 `_WRITE_ROLES`
 *    라 직원이 못 쓴다. 둘을 헷갈리면 100% 실패하는 버튼이 된다.
 */

export type ClockState = 'not_clocked_in' | 'clocked_in' | 'clocked_out';

export type ClockSession = {
  readonly state: ClockState;
  readonly workDate: string | null;
  readonly actualIn: string | null;
  readonly actualOut: string | null;
  readonly breakMinutes: number;
};

const STATES: readonly string[] = ['not_clocked_in', 'clocked_in', 'clocked_out'];

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function nullableText(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null;
}

/**
 * `GET /api/attendance/today` 응답을 읽는다.
 *
 * 🔒 **모르면 `null` 이다.** 여기서 `not_clocked_in` 으로 떨어뜨리면 화면이 출근 버튼을
 *    그리고, 이미 출근한 직원이 그것을 누른다. 근태는 되돌리기 어렵다 — 정정 요청과
 *    승인을 거쳐야 한다. "불러오지 못함"과 "아직 출근 안 함"은 화면에서 달라야 한다.
 */
export function parseClockToday(value: unknown): ClockSession | null {
  const envelope = record(value);
  const session = envelope ? record(envelope.session) : null;
  if (!session) return null;

  const state = session.state;
  if (typeof state !== 'string' || !STATES.includes(state)) return null;

  const rawBreak = session.break_minutes;
  const breakMinutes = typeof rawBreak === 'number' && Number.isFinite(rawBreak) && rawBreak >= 0
    ? Math.floor(rawBreak)
    : 0;

  return {
    state: state as ClockState,
    workDate: nullableText(session.work_date),
    actualIn: nullableText(session.actual_in),
    actualOut: nullableText(session.actual_out),
    breakMinutes,
  };
}

export type ClockAction =
  | { kind: 'clock-in'; label: string }
  | { kind: 'clock-out'; label: string }
  | { kind: 'none'; reason: string };

export function nextClockAction(session: ClockSession): ClockAction {
  if (session.state === 'not_clocked_in') return { kind: 'clock-in', label: '출근 찍기' };
  if (session.state === 'clocked_in') return { kind: 'clock-out', label: '퇴근 찍기' };
  // 🔒 다시 출근을 제안하지 않는다. 같은 날 두 번째 세션이 생기면 근태가 어긋나고
  //    정정 요청으로만 풀린다.
  // 상태 문구("오늘 근무를 마쳤습니다.")를 여기서 되풀이하지 않는다 — 같은 카드에서 같은
  // 말을 두 번 하면 읽는 사람은 둘이 다른 뜻인 줄 안다.
  return { kind: 'none', reason: '기록을 고쳐야 하면 근태 정정을 요청해 주세요.' };
}

/**
 * 🔒 출퇴근은 **직원 전용**이다(`_CLOCK_ROLES`). 모름(`null`·빈 문자열)은 허용이 아니다 —
 *    기본값이 관대하면 아무도 안 본 분기가 열려 있게 된다.
 */
export function canUseClock(role: string | null | undefined): boolean {
  return role === 'staff';
}

/**
 * 근무 상태 로드 결과 — **세 갈래**다 (PLAN_54 C4 Phase 7 · M5 Exit ③).
 *
 * 🔴 그 전에는 둘이었다. 그래서 점주가 `/work` 를 열면 백엔드 **403**(`_CLOCK_ROLES` 는
 *    `{staff}` 뿐이다)이 일반 장애로 접혀 이렇게 보였다:
 *
 *        확인하지 못했습니다.
 *        지금 근무 상태를 읽지 못해 출퇴근 버튼을 잠갔습니다.  [다시 확인]
 *
 *    **그 "다시 확인" 은 영원히 실패한다** — 역할이 바뀌지 않는 한 403 은 계속 403 이다.
 *    영구 차단을 일시 장애로 그리면 사용자는 오지 않을 순간을 기다린다
 *    ([[permanent-block-vs-transient-failure]]).
 */
export type ClockLoad =
  | { kind: 'ok'; data: ClockSession }
  | { kind: 'failed' }
  | { kind: 'forbidden' };

export function clockLoad(status: number, payload: unknown): ClockLoad {
  // 🔒 403 은 `failed` 로 **떨어지지 않는다.** 그것이 이 함수가 지키는 전부다.
  //    ⚠️ 순서 자체는 지금 판정을 바꾸지 않는다 — 403 본문에는 `session` 이 없어 어차피
  //       파싱이 `null` 이다(뮤테이션으로 확인: 순서를 바꿔도 12/12 통과). 먼저 두는 것은
  //       읽는 사람이 의도를 바로 보게 하려는 것이지 정확성 논거가 아니다.
  if (status === 403) return { kind: 'forbidden' };
  const parsed = status >= 200 && status < 300 ? parseClockToday(payload) : null;
  return parsed ? { kind: 'ok', data: parsed } : { kind: 'failed' };
}
