"""판정 결과 — 근거 없이는 만들어지지 않는다 (PLAN_61 Phase 5.12).

## 🔒 두 불변식이 이 계획의 두 결정을 코드로 고정한다

    ① 근거가 하나도 없으면 만들어지지 않는다        ← Q3 "판정은 agent" 의 안전 경계
    ② M0·M1 은 **단정할 수 없다**                   ← Q4·Q5 "기준이 약하면 단정 금지"

🥇 **생성자에 두면 우회 경로가 없다.** 검증 함수로 두면 부르는 것을 잊고, 프롬프트
가이드라인으로 두면 다음 프롬프트 수정에서 조용히 사라진다. 그리고 성숙도는 **차단 권한**
이므로 그 조용한 소실이 곧 권한 상승이다.

## M0 · M1 · M2+ 가 각각 무엇을 내는가

| 성숙도 | `status` | `signal` | 화면이 하는 말 |
|---|---|---|---|
| M0 | `None` | `None` | 관측만 기록한다. **아무 판정도 안 한다** |
| M1 | `None` | 필수 | *"평소와 다른데 맞나요?"* — 확인 요청 |
| M2·M3 | 필수 | `None` | `PASS`/`FAIL`/`INVALID` |

🔴 **M0 에서 아무 말도 안 하는 것과 관측을 기록하는 것은 다르다.** 기록해야 M1 이 자란다 —
관측이 쌓여야 `OBSERVED` 근거가 생긴다.

외부 무의존(Clean Arch).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from src.domain.entities.grounding import Grounding, GroundingKind, strongest_maturity
from src.domain.errors import InvalidValue
from src.domain.value_objects.maturity import Maturity

JudgeStatus = Literal["PASS", "FAIL", "INVALID"]


@dataclass(frozen=True)
class JudgeResult:
    """한 항목에 대한 판정. 🔒 **근거가 1개 이상 없으면 만들어지지 않는다.**"""

    subject_ref: str
    """무엇에 대한 판정인가 — `store:<uuid>` · `item:<id>` 등."""
    confidence: float
    groundings: tuple[Grounding, ...]
    rationale: str
    """왜 그렇게 판단했는가. 🔒 비면 거부 — 근거를 대고도 이유를 안 적으면 사람이 못 읽는다."""
    status: JudgeStatus | None = None
    """M2 이상에서만. 🔴 M0·M1 은 `None` — **단정하지 않는다.**"""
    signal: str | None = None
    """M1 의 *"평소와 다릅니다"*. 🔒 단정이 아니라 **확인 요청**이다."""
    escalated: bool = False

    def __post_init__(self) -> None:
        if not self.groundings:
            raise InvalidValue(
                "판정에는 근거가 최소 하나 있어야 한다 — 근거 없는 판정은 결과로 채택하지 않는다"
            )
        if not self.rationale.strip():
            raise InvalidValue("판정에는 이유가 있어야 한다")
        if not (0.0 <= self.confidence <= 1.0):
            raise InvalidValue(f"confidence 는 0~1 이다: {self.confidence}")

        maturity = self.maturity
        if maturity <= Maturity.M1 and self.status is not None:
            raise InvalidValue(
                f"{maturity.name} 기준으로는 단정할 수 없다 — 관측·신호까지다"
                f"(status={self.status!r}). 사람이 한 번 확인하면 M2 가 되고 그때 단정한다."
            )
        if maturity >= Maturity.M2 and self.status is None:
            # 🥇 반대 방향도 막는다. 안 막으면 M2 인데 아무 말도 안 하는 결과가 나오고,
            #    화면은 그것을 *"아직 판정 전"* 으로 그린다 — 판정은 이미 끝났는데.
            raise InvalidValue(f"{maturity.name} 근거가 있으면 판정을 내야 한다")
        if maturity is Maturity.M1 and not (self.signal or "").strip():
            raise InvalidValue("M1 은 신호 문장이 있어야 한다 — 아무 말도 안 하면 관측만 못하다")
        if maturity is not Maturity.M1 and self.signal is not None:
            raise InvalidValue("signal 은 M1 의 것이다 — 다른 성숙도에서 쓰면 두 채널이 겹친다")

    @property
    def maturity(self) -> Maturity:
        """근거들 중 가장 강한 것. 🔒 파생값 — 손으로 못 올린다."""
        return strongest_maturity(self.groundings)

    @property
    def provisional(self) -> bool:
        """근거가 **업종 기본값뿐**인가 — 화면이 *"임시 기준"* 이라 말해야 하는 경우(Q4).

        🔴 M1 이라고 전부 임시는 아니다. `OBSERVED`(이 매장 실측)는 우리가 지어낸 것이
        아니라 **그 매장에서 나온 값**이다. 둘을 같은 문구로 말하면 점주가 자기 데이터를
        우리 추측으로 오해한다.
        """
        return bool(self.groundings) and all(
            g.kind is GroundingKind.DEFAULT for g in self.groundings
        )

    @property
    def may_block(self) -> bool:
        """이 판정으로 영업을 막아도 되는가 (Q5)."""
        return self.maturity.can_block()


@dataclass(frozen=True)
class ObservationRecord:
    """M0 에서 남기는 것 — **판정이 아니라 관측**이다 (5.5).

    🔴 이것이 없으면 M0 는 영원히 M0 다. 관측이 쌓여야 `OBSERVED` 근거가 서고 M1 이 된다.
    *"근거가 없어서 아무것도 안 했다"* 와 *"근거가 없어서 관측만 남겼다"* 는 다른 제품이다.
    """

    subject_ref: str
    summary_ref: str
    signals: tuple[tuple[str, str], ...]
    note: str = ""

    def __post_init__(self) -> None:
        if not self.subject_ref.strip():
            raise InvalidValue("관측 기록에는 대상이 있어야 한다")
        if not self.summary_ref.strip():
            raise InvalidValue("관측 기록에는 관측 참조가 있어야 한다")
