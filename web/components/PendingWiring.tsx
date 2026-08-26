import type { ReactNode } from 'react';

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

export function PendingWiring({
  what,
  owner,
  children,
}: {
  what: string;
  owner: string;
  /**
   * 🔴 **이 컴포넌트는 JSX 사용처가 0건이었다** (PLAN_59 Phase 9 · 리뷰 F-08). 그래서
   *    `data-pending` 의 생산자도 0건이었고, *"진짜 미완"* 을 뜻하는 점선 표시가
   *    **제품 어디에도 나타나지 않았다** — 구별하려고 만든 구별이 화면에 없었던 것이다.
   *
   *    막고 있던 것은 모양이었다: 미완 자리는 대개 *목록*(무엇이 아직 없는지)인데 이
   *    컴포넌트는 문장 두 줄만 받았다. 그래서 `/work/more` 의 *'아직 준비 중'* 섹션이
   *    이것을 못 쓰고 자기 마크업을 따로 갖고 있었다.
   */
  children?: ReactNode;
}) {
  return (
    // 🔒 **점선은 여기서만 켠다** (PLAN_55 Phase C10). 같은 클래스를 쓰는 제품 패널
    //    60여 곳은 완성된 기능이라 실선이다 — 둘이 같은 생김새면 어느 쪽이든 거짓말이
    //    된다. `lib/design-tokens.test.ts` 가 이 표시의 유일한 생산자가 여기임을 센다.
    <section className="pending-wiring" data-pending="true">
      {/*
        🔴 **여기가 `<p>` 였다가 절 제목을 잃었다** (PLAN_59 Phase 9 실측). 이 블록을
           `/work/more` 의 *'아직 준비 중'* 섹션에 배선하면서 종전 `<h2>` 를 문단으로
           바꿔 버렸고, `staff-attendance.spec.ts` 가 그것을 잡았다 — 낭독기로 훑을 때
           **그 절이 목록에서 사라진다.**
        🔒 이 컴포넌트는 언제나 *하나의 절*이다. 그러니 제목도 언제나 제목이다.
      */}
      <h2 className="pending-wiring-what">{what}</h2>
      <p className="pending-wiring-owner">{owner}</p>
      {children}
    </section>
  );
}
