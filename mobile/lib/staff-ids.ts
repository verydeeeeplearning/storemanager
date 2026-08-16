/**
 * 사고 접수 보고 ID 생성 — `app/index.tsx`에서 추출 (PLAN_47 2.1).
 *
 * ## 왜 주입인가
 *
 * 원본은 `Date.now()`와 `Math.random()`을 직접 불렀다. 그러면 **테스트가 형식을 고정할 수
 * 없고**, 형식이 무너져도 아무도 모른다. 이 ID는 오프라인 큐의 멱등키로 쓰이므로
 * 형식이 무너지면 재전송이 중복 접수가 된다.
 *
 * 🔒 **actorId는 앞 8자만 쓴다.** 전체를 실으면 사고 보고서 식별자에 사용자 UUID가 통째로
 * 박히고, 그 문자열은 로그·큐·서버로 흘러간다.
 */

export type IdClock = () => number;
export type IdRandom = () => number;

/** actorId 접두 길이. 🔒 늘리면 식별자에 사용자 UUID가 더 실린다. */
export const ACTOR_PREFIX_LENGTH = 8;

export function newIncidentReportId(
  actorId: string,
  clock: IdClock = Date.now,
  random: IdRandom = Math.random,
): string {
  const prefix = actorId.slice(0, ACTOR_PREFIX_LENGTH);
  const stamp = clock().toString(36);
  const salt = random().toString(36).slice(2, 10);
  return `${prefix}-${stamp}-${salt}`;
}
