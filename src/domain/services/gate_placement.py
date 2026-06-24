"""게이트 배치규칙 검증 — 순수 도메인 (PLAN_33 P1 · 관통원칙 ③ 자율도∝결정론).

안쪽 자율 루프(L0/L1)는 결정론 Code Gate가 필수다. 이 규칙은 프롬프트가 아니라
`EvaluationContract`에 대한 코드 불변식으로 강제한다(SPEC §5.1). 게이트 임계값·calibration은
PLAN_11, 런타임 HITL/risk-tier 강제는 PLAN_27 소유 — 여기는 *배치 형상*만 검증한다.
"""
from __future__ import annotations

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import EnforcementMode, EvaluationContract, GateType

# 안쪽 자율 루프 — 선언됐다면 반드시 결정론 Code Gate를 1개 이상 가진다.
_INNER_LEVELS = frozenset({"L0_step", "L1_run"})


def validate_gate_placement(contract: EvaluationContract) -> None:
    """`EvaluationContract`의 게이트 배치 불변식을 강제. 위반 시 `InvalidValue`.

    ① 선언된 L0/L1 층은 CODE + DETERMINISTIC_BLOCK 게이트를 1개 이상 가진다(안쪽 결정론 필수).
    ② LLM_JUDGE 층은 judge_categories가 비어있지 않다(카테고리당 go/no_go judge).
    ③ L0 층은 HITL 금지(순수·side-effect 0이라 사람 개입 지점이 될 수 없다).
    """
    by_level: dict[str, list] = {}
    for lyr in contract.layers:
        if lyr.gate_type is GateType.LLM_JUDGE and not lyr.judge_categories:
            raise InvalidValue(
                f"{contract.capability} {lyr.level}: LLM_JUDGE는 judge_categories 필수"
            )
        if lyr.level == "L0_step" and lyr.gate_type is GateType.HITL:
            raise InvalidValue(f"{contract.capability} L0_step: HITL 금지(순수·side-effect 0)")
        by_level.setdefault(lyr.level, []).append(lyr)

    for level in _INNER_LEVELS:
        layers = by_level.get(level)
        if layers is None:
            continue
        has_code = any(
            lyr.gate_type is GateType.CODE
            and lyr.enforcement is EnforcementMode.DETERMINISTIC_BLOCK
            for lyr in layers
        )
        if not has_code:
            raise InvalidValue(
                f"{contract.capability} {level}: 안쪽 루프는 결정론 Code Gate 필수"
            )
