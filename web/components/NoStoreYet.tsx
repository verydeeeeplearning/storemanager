import type { ReactNode } from 'react';

/**
 * "아직 등록한 매장이 없습니다" 빈 상태 (PLAN_59 Phase 9 · 리뷰 F-08).
 *
 * 🔴 **같은 3줄이 9개 화면에 손으로 적혀 있었다.** 문장도 같고 구조도 같은데 임자가 없어서,
 *    문구를 고치려면 아홉 곳을 찾아야 했다 — 그리고 그중 하나를 놓치면 두 화면이 서로 다른
 *    말을 한다. 실제로 다음 줄(`owner`)은 화면마다 다른데, 그건 **옳다**: 무엇을 볼 수
 *    있게 되는지가 화면마다 다르기 때문이다. 그래서 **머리 문장만** 여기서 소유하고
 *    다음 줄은 각 화면이 준다.
 *
 * 🔒 **점선이 아니다.** 점선(`data-pending`)은 *"이 기능은 아직 만들지 않았다"* 는 뜻이었고,
 *    이 화면은 만들어져 있다 — 볼 것이 아직 없을 뿐이다. 둘을 같은 생김새로 만들면
 *    어느 쪽이든 거짓말이 된다. 점선을 달던 `PendingWiring` 은 2026-10-08 PLAN_70 D-36 에서
 *    지웠고, 지금 제품에는 점선이 없다.
 */

export function NoStoreYet({ children }: { children: ReactNode }) {
  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">아직 등록한 매장이 없습니다.</p>
      <p className="pending-wiring-owner">{children}</p>
    </section>
  );
}
