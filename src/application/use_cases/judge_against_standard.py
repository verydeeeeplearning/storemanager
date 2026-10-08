"""기준에 비추어 판단한다 — 기준이 없어도 돈다 (PLAN_61 Phase 5.13).

## 🔴 이 use case 가 두 결정을 동시에 만족시켜야 한다

    Q3  판정은 agent 의 몫이다        → 모델이 판단한다
    Q4  소규모에는 그 기준이 없다     → 기준이 0이어도 **돈다**

계획의 첫 판은 *"인용 없는 판정은 거부"* 였는데 그것은 문서가 없는 고객에게 **fail-closed**
다. 고치기 전의 코드는 반대로 빈 선언에 무조건 `PASS` 였다. **둘 다 판단이 아니다.**

## 무엇이 어디서 막히는가 — 게이트가 셋이고 서로를 대신하지 않는다

    ① 범위      `grounding_scope.verify_groundings`  근거가 admitted 밖이면 판정 전체를 버린다
    ② 성숙도    `JudgeResult.__post_init__`          M0·M1 은 단정하지 못한다
    ③ 자율성    아래 `_escalate`                     confidence·autonomy 가 낮으면 사람에게

🥇 ①만 있으면 M1 근거로 단정할 수 있고, ②만 있으면 지어낸 CONFIRMED 근거로 M2 가 된다.

## M0 은 실패가 아니다

근거가 하나도 없으면 `ObservationRecord` 를 돌려준다 — **관측만 기록한다.** 기록해야 M1 이
자란다(관측이 쌓여야 `OBSERVED` 근거가 선다). *"근거가 없어서 아무것도 안 했다"* 와
*"근거가 없어서 관측만 남겼다"* 는 다른 제품이다([[zero-firings-looks-like-idle]]).

포트에만 의존(Clean Arch).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.domain.entities.grounding import Grounding
from src.domain.entities.judge_result import JudgeResult, JudgeStatus, ObservationRecord
from src.domain.errors import InvalidValue
from src.domain.services.grounding_scope import AdmittedGrounds, verify_groundings
from src.domain.value_objects.enums import AutonomyLevel
from src.domain.value_objects.maturity import Maturity

if TYPE_CHECKING:
    from src.domain.interfaces.ports import GroundingRepositoryPort, Observation, WorkflowBinding

DEFAULT_CONFIDENCE_FLOOR = 0.6
"""이 아래면 사람에게 올린다. ⚠️ 상한이 아니라 **바닥**이다([[whose-limit-is-this]])."""

_MIN_AUTONOMY = AutonomyLevel.L3
"""자동 판정/조치에 필요한 최소 autonomy.

🔒 옛 `evaluate_manual_check` 의 규율을 승계한다(그 use case 는 PLAN_70 Phase 3 D-23 에서 지웠다).
"""


@dataclass(frozen=True)
class JudgeAsk:
    """모델에게 건네는 것. 🔒 admitted 근거를 **함께** 준다 — 밖의 것을 대지 못하게."""

    subject_ref: str
    item_id: str
    observation: Observation
    admitted: AdmittedGrounds


@dataclass(frozen=True)
class JudgeDecision:
    """모델이 돌려준 것 — **아직 검증 전이다.**

    🔴 이 타입이 `JudgeResult` 와 분리돼 있는 것이 요점이다. 모델 출력이 곧 결과가 되면
    검증을 건너뛸 자리가 생긴다. 여기서 저기로 가는 유일한 길이 아래 함수다.
    """

    rationale: str
    confidence: float
    groundings: tuple[Grounding, ...]
    status: JudgeStatus | None = None
    signal: str | None = None


JudgeModel = Callable[[JudgeAsk], JudgeDecision]
"""판정자. 🔒 실 구현은 `ModelGatewayPort` 뒤에 있다 — use case 는 그것을 모른다."""


def _escalate(
    *, maturity: Maturity, confidence: float, autonomy_level: AutonomyLevel, floor: float
) -> bool:
    """사람에게 올릴 것인가.

    🔴 **M1 은 이중으로 올리지 않는다.** M1 은 이미 *"평소와 다른데 맞나요?"* 라는 확인
    요청이다. 거기에 escalated 를 또 세우면 **알림이 두 번 간다** — 점주는 같은 건을 두 번
    보고, 둘 중 하나를 처리하면 나머지가 유령으로 남는다.
    """
    if maturity <= Maturity.M1:
        return False
    return confidence < floor or autonomy_level < _MIN_AUTONOMY


def judge_against_standard(
    *,
    binding: WorkflowBinding,
    tenant_id: str,
    item_id: str,
    observation: Observation,
    judge: JudgeModel,
    autonomy_level: AutonomyLevel,
    groundings: GroundingRepositoryPort,
    confidence_floor: float = DEFAULT_CONFIDENCE_FLOOR,
) -> JudgeResult | ObservationRecord:
    """근거에 비추어 판단한다.

    ⚠️ `tenant_id` 를 **명시로 받는다.** `binding.subject_ref`(`store:<uuid>`)에서
    파생하려다 접두사(`"store"`)를 테넌트로 넘길 뻔했다 — 저장소가 RLS 로 다시 막으므로
    조용히 빈 결과가 되고, 그러면 **모든 매장이 M0** 로 보인다(원인을 안 닮는 증상).

    근거가 하나도 없으면 **판정하지 않고 관측만 기록한다** — 실패가 아니라 설계다.
    """
    admitted = groundings.admitted_for(
        tenant_id=tenant_id, declaration_ref=binding.declaration_ref, item_id=item_id
    )
    if admitted.is_empty:
        # 🔴 M0. 여기서 예외를 내면 **기준이 없는 매장 전부**가 fail-closed 된다 — 그것이
        #    이 제품의 기본 상태이므로 다수 경로가 죽는다.
        return ObservationRecord(
            subject_ref=binding.subject_ref,
            summary_ref=observation.summary_ref,
            signals=tuple(sorted(observation.signals.items())),
            note="기준이 아직 없어 판정하지 않았습니다. 관측만 기록합니다.",
        )

    decision = judge(
        JudgeAsk(
            subject_ref=binding.subject_ref,
            item_id=item_id,
            observation=observation,
            admitted=admitted,
        )
    )
    if not decision.groundings:
        raise InvalidValue("판정에 근거가 없다 — 결과로 채택하지 않는다")

    # ① 범위: 지어낸 근거가 하나라도 섞이면 판정 **전체**를 버린다.
    verify_groundings(decision.groundings, admitted)

    maturity = max((g.maturity for g in decision.groundings), default=Maturity.M0)
    # ② 성숙도는 `JudgeResult` 생성자가 강제한다 — 여기서 다시 세지 않는다(두 벌이 된다).
    return JudgeResult(
        subject_ref=binding.subject_ref,
        confidence=decision.confidence,
        groundings=decision.groundings,
        rationale=decision.rationale,
        status=decision.status,
        signal=decision.signal,
        escalated=_escalate(
            maturity=maturity,
            confidence=decision.confidence,
            autonomy_level=autonomy_level,
            floor=confidence_floor,
        ),
    )
