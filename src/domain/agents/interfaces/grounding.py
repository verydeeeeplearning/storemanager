"""근거 대조 포트.

설계서 7장의 4축 중 유일하게 모델을 부르는 축. Phase 5에서 review 슬롯 모델에
연결된다. 유스케이스는 이 인터페이스만 알고, 무엇이 꽂혔는지 모른다.
"""

from __future__ import annotations

from typing import Protocol


class GroundingPort(Protocol):
    """근거 축. 4축 중 유일하게 모델을 부른다.

    구현체는 **Analyst와 다른 모델**을 써야 한다(설계서 7.1). 같은 모델이 같은
    컨텍스트로 자기 판정을 검토하면 통과율만 올라간다.

    그리고 `claim`과 원문 발췌만 받는다 — Analyst의 추론 과정은 넘기지 않는다.
    시그니처 자체가 그 계약이다: claim, quotes 외에는 넘길 자리가 없다.
    """

    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool: ...
