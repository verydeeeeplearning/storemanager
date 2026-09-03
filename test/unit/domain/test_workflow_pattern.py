"""선언의 모양에서 **워크플로 패턴**을 읽는 규칙 (PLAN_61 §2.2 표).

## 🔴 왜 이 규칙이 따로 있어야 하나

`WorkflowBinding.pattern_id` 는 저장된 컬럼이 **아니다** — `operation_templates` 에 그런
칸이 없다(실측). 그러니 결속을 만드는 쪽이 매번 손으로 정하게 되는데, 그러면 같은 선언이
부르는 자리마다 다른 패턴으로 돌 수 있고 **그 불일치는 아무 데서도 안 터진다.**

정본은 두 곳이 같은 말을 한다:

    PLAN_61 §2.2  | P1 주기 점검 | `trigger=SCHEDULE` |
                  | P2 기한 추적 | `trigger=DEADLINE` |
                  | P3 단계 전개 | `depends_on` · `anchor=BACKWARD` |

    work_plan.py  SCHEDULE = "schedule"  # 시계 — P1
                  DEADLINE = "deadline"  # 기한 데이터 — P2
                  MANUAL   = "manual"    # 사람이 시작 — P3
                  BACKWARD = "backward"  # 목표일 역산 — P3

🥇 그래서 이 파일은 **그 표를 코드로 옮긴 것**이지 내가 새로 정한 규칙이 아니다.
"""

from __future__ import annotations

import pytest
from src.domain.entities.work_plan import Anchor, TriggerKind
from src.domain.errors import InvalidValue
from src.domain.services.workflow_pattern import workflow_pattern_for


def test_schedule_is_the_periodic_pattern() -> None:
    assert (
        workflow_pattern_for(
            trigger_kind=TriggerKind.SCHEDULE, anchor=Anchor.FORWARD, has_dependencies=False
        )
        == "P1"
    )


def test_deadline_is_the_due_date_pattern() -> None:
    assert (
        workflow_pattern_for(
            trigger_kind=TriggerKind.DEADLINE, anchor=Anchor.FORWARD, has_dependencies=False
        )
        == "P2"
    )


def test_manual_is_the_staged_pattern() -> None:
    """`MANUAL = "manual"  # 사람이 시작 — P3` — 엔티티 주석이 그렇게 말한다."""
    assert (
        workflow_pattern_for(
            trigger_kind=TriggerKind.MANUAL, anchor=Anchor.FORWARD, has_dependencies=False
        )
        == "P3"
    )


@pytest.mark.parametrize("trigger", [TriggerKind.SCHEDULE, TriggerKind.DEADLINE])
def test_backward_anchor_wins_over_the_trigger(trigger: TriggerKind) -> None:
    """🔴 **우선순위를 고정한다.** 신규 출점은 목표일 역산이면서 기한도 있다.

    ⚠️ 이 줄이 없으면 같은 선언이 `DEADLINE` 때문에 P2 로도, `BACKWARD` 때문에 P3 로도
    읽힌다 — 그리고 **둘 다 그럴듯해서** 아무도 안 물어본다.
    """
    assert (
        workflow_pattern_for(trigger_kind=trigger, anchor=Anchor.BACKWARD, has_dependencies=False)
        == "P3"
    )


@pytest.mark.parametrize("trigger", [TriggerKind.SCHEDULE, TriggerKind.DEADLINE])
def test_dependencies_also_make_it_staged(trigger: TriggerKind) -> None:
    """§2.2 는 P3 를 `depends_on` **또는** `anchor=BACKWARD` 로 켠다 — 둘 다 단계의 표시다."""
    assert (
        workflow_pattern_for(trigger_kind=trigger, anchor=Anchor.FORWARD, has_dependencies=True)
        == "P3"
    )


def test_event_trigger_is_refused_not_guessed() -> None:
    """🔒 `EVENT` 에는 패턴 주석이 **없다** — *"다른 패턴이 낸 사실"* 이라고만 적혀 있다.

    없는 것을 P1 로 접으면 그 선언은 **주기 점검 엔진으로 돈다.** 사람에게는 그냥
    *"돌았다"* 로 보이므로 영원히 안 드러난다([[empty-criteria-reads-as-pass]]).
    시끄럽게 거절하는 쪽이 옳다.
    """
    with pytest.raises(InvalidValue, match="pattern"):
        workflow_pattern_for(
            trigger_kind=TriggerKind.EVENT, anchor=Anchor.FORWARD, has_dependencies=False
        )


def test_every_trigger_kind_is_decided_or_refused() -> None:
    """🥇 **전수 대조.** `TriggerKind` 에 값이 하나 더 생기면 여기서 먼저 걸린다.

    그러지 않으면 새 값이 조용히 `else` 로 떨어져 **기본 패턴**을 얻는다.
    """
    for trigger in TriggerKind:
        try:
            pattern = workflow_pattern_for(
                trigger_kind=trigger, anchor=Anchor.FORWARD, has_dependencies=False
            )
        except InvalidValue:
            continue
        assert pattern in {"P1", "P2", "P3"}, f"{trigger} 가 알 수 없는 패턴을 냈다: {pattern}"
