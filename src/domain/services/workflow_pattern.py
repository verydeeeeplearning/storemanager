"""선언의 모양 → 워크플로 패턴 (PLAN_61 §2.2).

## 🔴 이 규칙이 없으면 결속을 만드는 자리마다 패턴을 손으로 정한다

`WorkflowBinding.pattern_id` 를 저장하는 컬럼은 **없다**(`operation_templates` 실측).
그래서 이 값은 언제나 **파생**이고, 파생 규칙이 한 곳에 없으면 부르는 자리마다
자기 나름의 답을 낸다 — 그리고 그 불일치는 실행이 성공하므로 아무 데서도 안 터진다.

## 🥇 규칙의 출처는 둘이고 서로 같은 말을 한다

계획서 §2.2 의 표와 `work_plan.py` 의 enum 주석(`# 시계 — P1`, `# 목표일 역산 — P3`)이
같은 매핑을 적고 있다. 이 모듈은 **그것을 옮긴 것**이지 새 판단이 아니다.

## 🔒 모르는 모양은 기본값이 아니라 거절이다

`EVENT` 에는 패턴 주석이 없다 — *"다른 패턴이 낸 사실"* 이다. 그것을 P1 로 접으면
그 선언이 **주기 점검 엔진**으로 돌고, 사람 눈에는 정상 실행과 구별되지 않는다
([[empty-criteria-reads-as-pass]]).
"""

from __future__ import annotations

from src.domain.entities.work_plan import Anchor, TriggerKind
from src.domain.errors import InvalidValue

__all__ = ["workflow_pattern_for"]

#: 트리거만으로 정해지는 패턴. `MANUAL` 이 P3 인 것은 enum 주석이 정한다.
_BY_TRIGGER: dict[TriggerKind, str] = {
    TriggerKind.SCHEDULE: "P1",
    TriggerKind.DEADLINE: "P2",
    TriggerKind.MANUAL: "P3",
}


def workflow_pattern_for(
    *, trigger_kind: TriggerKind, anchor: Anchor, has_dependencies: bool
) -> str:
    """`'P1'` · `'P2'` · `'P3'` 중 하나. 정할 수 없으면 `InvalidValue`.

    ⚠️ **우선순위가 규칙의 일부다.** 신규 출점은 기한도 있고 역산도 한다 — 그때 P2 와 P3
    둘 다 그럴듯하므로, 어느 쪽이 이기는지를 코드가 말해야 한다. 단계의 표시(`BACKWARD`
    또는 `depends_on`)가 트리거를 이긴다: 단계 전개는 **더 구체적인 모양**이다.
    """
    if anchor is Anchor.BACKWARD or has_dependencies:
        return "P3"
    pattern = _BY_TRIGGER.get(trigger_kind)
    if pattern is None:
        raise InvalidValue(
            f"cannot derive a workflow pattern from trigger {trigger_kind.value!r}; "
            "declare it with schedule/deadline/manual, or give it a staged shape"
        )
    return pattern
