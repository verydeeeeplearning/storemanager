/**
 * **화면에 보이는 날짜·시각의 단일 출처** (PLAN_59 Phase 8 · 리뷰 A-14 · Z-02).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * 같은 종류의 값이 화면마다 다른 모양이었고, 세 화면은 **한 화면 안에서** 두 모양을
 * 섞었다 — `Intl.DateTimeFormat` 을 부르는 자리가 **24곳**, 각자 옵션을 손으로 적었다.
 *
 * | 모양 | 어디 |
 * |---|---|
 * | `2026. 8. 26.` | 지원사업 마감·발주 제안·위임 정책 |
 * | `8. 26.` | 재고 목록 |
 * | `2026년 8월 26일` | 구성원 명부·직원 계정·D-day |
 * | `8월 26일` | 초대 만료 |
 * | `8월 26일 08:56` | 오늘 브리핑·마진 관찰·매장 이력 |
 * | `2026. 8. 26. 오전 8:56:00` | 위임 정책 이력 |
 * | `08-26 08:56` | 구 프로토타입 셸 (**시간대 지정도 빠져 있었다**) |
 * | `오전 09:00` | 근무 시간대 |
 *
 * ## 🔒 규칙
 *
 * | 무엇 | 어떻게 | 왜 |
 * |---|---|---|
 * | 올해 날짜 | `8월 26일` | 해를 적으면 매 줄이 길어지고, 대부분이 올해다 |
 * | 다른 해 | `2026년 8월 26일` | 해가 다르면 그것이 **가장 중요한 사실**이다 |
 * | 시각까지 | `8월 26일 08:56` | 24시간 — `오전/오후` 는 같은 폭에서 세 글자를 더 먹는다 |
 * | 요일이 필요할 때 | `8월 26일 (수)` | 근무·근태는 요일이 곧 정보다 |
 * | 차트 축 | `08-26` | 축은 문장이 아니라 눈금이다(`chartTick`) |
 *
 * ⚠️ **`year: 'always'` 는 규칙의 예외가 아니라 규칙의 인자다.** 지원사업 마감처럼 여러
 *    해의 공고가 한 목록에 섞이는 자리는 올해여도 해를 적어야 구별된다 — 그 판단은
 *    **부르는 쪽**이 하고, 모양은 여전히 여기 하나가 만든다.
 *
 * ## ⚠️ 시간대
 *
 * **모든 판정이 서울 기준이다.** *"올해인가"* 를 UTC 로 물으면 KST 00~09시에 12월 31일이
 * 작년으로 보이고, 그 결함은 **하루 중 9시간만** 나타난다
 * ([[timezone-boundary-defects]]). 그래서 연도도 `Intl` 로 뽑는다 —
 * `date.getFullYear()` 는 실행 기계의 시간대를 쓴다.
 *
 * 🔒 **이 파일은 import 가 0개다.** 서버·클라이언트 양쪽에서 쓰이므로 무엇도 끌어오지
 *    않는다([[import-pulls-the-whole-file]]).
 */

const SEOUL = 'Asia/Seoul';

const YEAR = new Intl.DateTimeFormat('en-CA', { timeZone: SEOUL, year: 'numeric' });
const DAY_ONLY = new Intl.DateTimeFormat('ko-KR', { timeZone: SEOUL, month: 'long', day: 'numeric' });
const DAY_WITH_YEAR = new Intl.DateTimeFormat('ko-KR', {
  timeZone: SEOUL,
  year: 'numeric',
  month: 'long',
  day: 'numeric',
});
const CLOCK = new Intl.DateTimeFormat('en-GB', {
  timeZone: SEOUL,
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});
const EXACT_CLOCK = new Intl.DateTimeFormat('en-GB', {
  timeZone: SEOUL,
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
});
const ISO_WITH_SECONDS = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/;
const DOW_SHORT = new Intl.DateTimeFormat('ko-KR', { timeZone: SEOUL, weekday: 'short' });
const DOW_LONG = new Intl.DateTimeFormat('ko-KR', { timeZone: SEOUL, weekday: 'long' });
const TICK = new Intl.DateTimeFormat('en-CA', { timeZone: SEOUL, month: '2-digit', day: '2-digit' });

export type DateOptions = {
  /** 무엇을 "올해" 로 볼 것인가. 테스트가 시계를 주입한다. */
  readonly now?: Date;
  /** `always` 면 올해여도 해를 적는다 — 여러 해가 한 목록에 섞이는 자리. */
  readonly year?: 'auto' | 'always';
};

export type DateTimeOptions = DateOptions & {
  /** `exact` 는 aware ISO 원문의 초와 소수초를 그대로 표시한다. */
  readonly precision?: 'minute' | 'exact';
};

/**
 * 못 읽은 값을 **지어내지 않는다.**
 *
 * 🔒 `new Date('알 수 없음')` 은 `Invalid Date` 이고, 그것을 그대로 format 하면
 *    `Invalid Date` 라는 영문이 화면에 뜬다 — 오류가 아니라 **은어**다. 부르는 쪽이
 *    `null` 을 받아 자기 화면에 맞는 문장을 고르게 한다.
 */
function parse(value: string | Date | number | null | undefined): Date | null {
  if (value === null || value === undefined || value === '') return null;
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.valueOf()) ? null : date;
}

/** `8월 26일` — 다른 해면(또는 `year: 'always'`) `2026년 8월 26일`. 못 읽으면 `null`. */
export function displayDate(
  value: string | Date | number | null | undefined,
  options: DateOptions = {},
): string | null {
  const date = parse(value);
  if (!date) return null;
  const sameYear = YEAR.format(date) === YEAR.format(options.now ?? new Date());
  return sameYear && options.year !== 'always' ? DAY_ONLY.format(date) : DAY_WITH_YEAR.format(date);
}

/**
 * 기본은 `8월 26일 08:56`. `exact` 는 초와 ISO 원문의 소수초까지 표시한다.
 * Date는 millisecond까지만 보존하므로 소수초를 Date에서 재생성하지 않는다.
 * 정확한 원문이 없는 Date/number/날짜만 입력은 `exact`에서 null이다.
 */
export function displayDateTime(
  value: string | Date | number | null | undefined,
  options: DateTimeOptions = {},
): string | null {
  const date = parse(value);
  if (!date) return null;
  if (options.precision === 'exact') {
    const source = typeof value === 'string' ? ISO_WITH_SECONDS.exec(value) : null;
    if (!source) return null;
    return `${displayDate(date, options)} ${EXACT_CLOCK.format(date)}${source[1] ?? ''}`;
  }
  return `${displayDate(date, options)} ${CLOCK.format(date)}`;
}

/**
 * `8월 26일 (수)` — 요일이 곧 정보인 자리(근무·근태)에만 쓴다.
 * `weekday: 'long'` 이면 `8월 26일 수요일` (화면 제목용).
 */
export function displayDateWeekday(
  value: string | Date | number | null | undefined,
  options: DateOptions & { readonly weekday?: 'short' | 'long' } = {},
): string | null {
  const date = parse(value);
  if (!date) return null;
  const day = displayDate(date, options);
  return options.weekday === 'long'
    ? `${day} ${DOW_LONG.format(date)}`
    : `${day} (${DOW_SHORT.format(date)})`;
}

/** `08:56` — 24시간. 날짜 없이 시각만 필요한 자리(근무 시간대·출퇴근). */
export function displayTime(value: string | Date | number | null | undefined): string | null {
  const date = parse(value);
  return date ? CLOCK.format(date) : null;
}

/** `수` — 요일만. 표 열 머리처럼 날짜가 이미 옆에 있는 자리. */
export function displayWeekday(value: string | Date | number | null | undefined): string | null {
  const date = parse(value);
  return date ? DOW_SHORT.format(date) : null;
}

/**
 * `08-26` — **차트 축 전용**.
 *
 * ⚠️ 문장 안에 쓰지 마라. 축은 눈금이 촘촘해야 하므로 짧은 것이 옳지만, 문장 속에서는
 *    그 형태가 곧 리뷰가 센 여덟 모양 중 하나가 된다.
 */
export function chartTick(value: string | Date | number | null | undefined): string | null {
  const date = parse(value);
  // ⚠️ `en-CA` 에 월·일만 주면 이미 `08-26` 이다 — 자르면 빈 문자열이 된다(생각하지 말고 재라).
  return date ? TICK.format(date) : null;
}
