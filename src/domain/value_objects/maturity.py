"""기준 성숙도 M0~M3 (PLAN_61 Phase 2 · 사용자 결정 Q4).

🔴 **소규모 프랜차이즈·자영업에는 명문 기준이 없다.** 없는 기준을 상세히 요구하는 화면은
UX 를 망가뜨리고, 기준이 없다고 시스템이 멈추면 제품이 아니다. 그래서 기준을 **입력이 아니라
산출물**로 놓고, 그 성숙도를 1급 개념으로 둔다.

    M0 없음    근거 없음                     관측만 기록, 판정하지 않는다
    M1 추정    이 매장 분포 · 업종 기본값     "평소와 다른데 맞나요" — 단정하지 않는다
    M2 확인됨  사람이 한 번 ✓                판정한다. **여기부터 차단 가능** (Q5)
    M3 문서    원문 span                     판정 + 차단

🔒 **파생값이다.** 근거에서 계산하고 손으로 올릴 수 없다 — 쓰기 가능한 필드로 두면 언젠가
시드나 마이그레이션이 M2 를 박고, 그러면 **확인받지 않은 기준이 차단 권한을 갖는다.**

외부 무의존(Clean Arch). Phase 5 의 `Grounding` 이 같은 값을 쓴다.
"""

from __future__ import annotations

from enum import IntEnum


class Maturity(IntEnum):
    """기준 성숙도.

    🔒 `IntEnum` 인 것은 **비교가 의미를 갖기 때문**이다 — `>= M2` 가 곧 차단 자격이다.
    """

    M0 = 0
    M1 = 1
    M2 = 2
    M3 = 3

    def can_block(self) -> bool:
        """차단해도 되는가 — 사람이 한 번 확인한 기준부터다(Q5)."""
        return self >= Maturity.M2

    def may_assert_a_verdict(self) -> bool:
        """단정해도 되는가. M0·M1 은 관측·신호까지다."""
        return self >= Maturity.M2
