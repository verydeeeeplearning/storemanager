"""행위자 값 객체 — 누가, 어떤 자율도로.

런타임 컨텍스트로 주입된다. 매장 스코프(store_id)처럼 **호출자가 코드로** 넣고,
모델은 채우지 못한다. 집행·승인 경계(HITL)의 주체이자 근거다.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.agents.value_objects.enums import (
    ActorRole,
    Autonomy,
    AutonomyDecision,
    ExecutionKind,
)
from src.domain.agents.value_objects.ids import ActorId


@dataclass(frozen=True, slots=True)
class Actor:
    """한 런의 행위자."""

    actor_id: ActorId
    role: ActorRole
    autonomy: Autonomy

    def decision_for(self, kind: ExecutionKind) -> AutonomyDecision:
        """이 행위자가 주어진 성격의 행동을 할 수 있는가."""
        return self.autonomy.decision_for(kind)

    @classmethod
    def system(cls, actor_id: ActorId) -> Actor:
        """사람 없는 배치(patrol)의 기본 행위자 — 관찰만, 집행 불가."""
        return cls(actor_id=actor_id, role=ActorRole.SYSTEM, autonomy=Autonomy.OBSERVE_ONLY)
