/**
 * 서울 기준 달력 값 — 이 레포에서 **유일하게** `YYYY-MM-DD` 를 만드는 자리.
 *
 * 🔴 **왜 한 곳인가.** 이 값을 만드는 코드가 2026-08-23 기준 `web/` 안에 **아홉 군데**
 *    있었고, 그중 여섯이 *"오늘"* 을 네 가지 이름(`seoulToday`·`koreaToday`×2·
 *    `koreaDate`×2·이름 없는 인라인)으로 각자 계산하고 있었다. 전부 같은 식이었으므로
 *    당시 결함은 없었다 — 위험한 것은 **다음 사람**이다.
 *
 * 🔒 시간대를 틀리면 오류가 나지 않는다. `new Date().toISOString().slice(0, 10)` 는
 *    완벽히 정상인 문자열을 돌려주고, KST 00:00~09:00 에만 **하루 전** 날짜가 된다.
 *    하루 중 9시간만 틀리고 15시간은 맞으므로 낮에 확인하면 영원히 정상으로 보이고,
 *    화면에는 빈 목록이 뜬다 — 빈 목록은 렌더에 **성공**한다.
 *    (실측 2026-08-21: 시드가 UTC 날짜로 심어 마진 화면이 `blocked` 였다.)
 *
 * ⚠️ **브라우저 시간대를 믿지 않는다.** 이 앱은 어디서든 열릴 수 있고 서버는 UTC 다.
 *    영업일은 매장의 시간대이지 보는 사람의 시간대가 아니다.
 *
 * 이 파일은 **import 가 0개**다. 공유 어휘가 무언가를 끌고 오면 그것을 쓰는 클라이언트
 * 컴포넌트 번들에 서버 전용 의존이 따라 들어간다.
 */

const SEOUL_YMD = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Seoul',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});

/** 그 순간의 서울 날짜 (`YYYY-MM-DD`). */
export function seoulDate(instant: Date): string {
  return SEOUL_YMD.format(instant);
}

/** 서울 기준 오늘 (`YYYY-MM-DD`). */
export function seoulToday(now: Date = new Date()): string {
  return seoulDate(now);
}

/** 서울 기준 이번 달 (`YYYY-MM`). */
export function seoulMonth(now: Date = new Date()): string {
  return seoulDate(now).slice(0, 7);
}
