/**
 * "아직 배선 전" 빈 상태 (PLAN_49 M1.2).
 *
 * 🔒 **숫자를 지어내지 않는다.** 이전 웹 표면은 `₩1,240,000`·`청춘로 커피` 같은 값을
 *    정적으로 박아 두고 있었고, 그것이 실제 지표처럼 읽혔다. `lib/surfaces.test.ts` 가
 *    그 회귀를 막고 있으며 여기도 같은 규칙을 따른다 — 화면이 비어 있는 것은 결함이
 *    아니라 **정직한 상태**다.
 *
 * 🔒 잠긴 기능(게이트)에는 이걸 쓰지 않는다. 게이트는 "준비 중"이 아니라 **자물쇠와
 *    해제 조건**으로 표현해야 한다(`42` §3 · `_설계브리프` §6-2).
 */

export function PendingWiring({ what, owner }: { what: string; owner: string }) {
  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">{what}</p>
      <p className="pending-wiring-owner">{owner}</p>
    </section>
  );
}
