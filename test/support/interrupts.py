"""HITL 인터럽트 스냅샷 대역 — **실측 모양** 하나만 둔다 (PLAN_58 Phase 7).

`AgentGraphDriver` 가 인터럽트에서 `(action, detail)` 을 꺼내 검토함 행을 만든다. 그
모양은 지어낸 것이 아니라 **exe01 첫 실 run 의 체크포인트를 디코드해 옮긴 것**이다
(2026-08-26).

🔒 그래서 사본을 두지 않는다. 같은 사실을 두 파일이 각자 들고 있으면 LangGraph 가
   모양을 바꿀 때 **한쪽만 고쳐지고 둘 다 맞아 보인다**([[sync-list-cannot-count-itself]]).
   지금 이것을 읽는 곳은 둘이다 — 파서 센서(`test_interrupt_becomes_an_approval_row`)와
   조립 센서(`test_tick_driver_composition`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.infrastructure.agents.tools.execute import EXECUTE_TOOL

ACTION = "마감 체크리스트 재제출 요청"
DETAIL = "담당자에게 오늘 안에 '마감 시재 확인'과 '마감 문단속'을 사진으로 제출하도록 요청합니다."
STORE_ID = "22222222-2222-4222-8222-222222222222"


@dataclass
class Interrupt:
    value: Any


@dataclass
class Task:
    interrupts: tuple[Any, ...] = ()


@dataclass
class Snapshot:
    """`graph.get_state()` 가 돌려주는 것 중 driver 가 읽는 칸만."""

    interrupts: tuple[Any, ...] = ()
    tasks: tuple[Any, ...] = ()
    next: tuple[str, ...] = ()
    created_at: str | None = None
    values: dict[str, Any] = field(default_factory=dict)


def execution_interrupt(
    name: str = EXECUTE_TOOL,
    *,
    action: str = ACTION,
    detail: str = DETAIL,
) -> Interrupt:
    """🥇 실측 모양. 지어낸 모양으로 테스트하면 파서는 통과하고 실물에서 빗나간다."""

    return Interrupt(
        value={
            "action_requests": [
                {
                    "name": name,
                    "args": {"store_id": STORE_ID, "action": action, "detail": detail},
                }
            ],
            "review_configs": [
                {"action_name": name, "allowed_decisions": ["approve", "edit", "reject"]}
            ],
        }
    )


class InterruptingGraph:
    """도구가 **실행되기 전에** 멈추는 그래프 — HITL 이 실제로 하는 일.

    첫 `get_state` 는 빈 이력(최초 구동)이고, `invoke` 뒤에는 집행 요청을 실은 인터럽트다.
    실 그래프·실 모델 없이 driver 의 그 분기만 태운다.
    """

    def __init__(self, *, action: str = ACTION, detail: str = DETAIL) -> None:
        self._interrupt = execution_interrupt(action=action, detail=detail)
        self._ran = False
        self.invocations: list[Any] = []

    def get_graph(self) -> Any:
        """조각 크기(`piece_recursion_limit`)를 정하려고 운영 driver 가 노드 이름을 읽는다."""
        return type("G", (), {"nodes": {"model": None, "tools": None}})()

    def get_state(self, _config: dict) -> Snapshot:
        if not self._ran:
            return Snapshot()
        return Snapshot(
            next=("tools",),
            tasks=(Task(interrupts=(self._interrupt,)),),
            created_at="2026-08-26",
        )

    def invoke(
        self, payload: Any, _config: dict, context: Any = None, *, durability: str = "async"
    ) -> None:
        assert durability == "sync"
        del context
        self._ran = True
        self.invocations.append(payload)
