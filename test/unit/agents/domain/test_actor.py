"""Actor — 누가 행위하는가 + 무엇이 허용되는가.

런타임 컨텍스트로 주입되는 행위자. 점주/직원/전문가/시스템(배치)을 구분하고,
자율도 4등급이 "관찰/초안/집행" 각각에 대해 허용·승인필요·거부를 정한다.
이 정책이 HITL 경계의 근거가 된다(설계서 8.x 자율도).
"""

import pytest
from src.domain.agents.errors import InvalidIdentifierError
from src.domain.agents.value_objects.actor import Actor
from src.domain.agents.value_objects.enums import (
    ActorRole,
    Autonomy,
    AutonomyDecision,
    ExecutionKind,
)
from src.domain.agents.value_objects.ids import ActorId


class TestActorId:
    def test_valid_id(self) -> None:
        assert ActorId("owner-001").value == "owner-001"

    def test_str_is_the_value(self) -> None:
        assert str(ActorId("owner-001")) == "owner-001"

    def test_rejects_path_separator(self) -> None:
        with pytest.raises(InvalidIdentifierError):
            ActorId("owner/../root")

    def test_rejects_blank(self) -> None:
        with pytest.raises(InvalidIdentifierError):
            ActorId("")


class TestActorRole:
    @pytest.mark.parametrize(
        ("role", "can_approve"),
        [
            (ActorRole.OWNER, True),
            (ActorRole.EXPERT, True),
            (ActorRole.STAFF, False),
            (ActorRole.SYSTEM, False),
        ],
    )
    def test_can_approve(self, role: ActorRole, can_approve: bool) -> None:
        assert role.can_approve is can_approve

    def test_system_is_not_human(self) -> None:
        # 사람 없는 배치(patrol)는 SYSTEM. 인터럽트가 걸리면 정지이므로 집행 툴을 안 준다.
        assert ActorRole.SYSTEM.is_human is False
        assert ActorRole.OWNER.is_human is True


class TestAutonomyPolicy:
    @pytest.mark.parametrize(
        ("autonomy", "kind", "expected"),
        [
            # 관찰은 언제나 허용
            (Autonomy.OBSERVE_ONLY, ExecutionKind.OBSERVE, AutonomyDecision.ALLOW),
            (Autonomy.PROPOSE, ExecutionKind.OBSERVE, AutonomyDecision.ALLOW),
            (Autonomy.EXECUTE_WITH_APPROVAL, ExecutionKind.OBSERVE, AutonomyDecision.ALLOW),
            (Autonomy.EXECUTE_AUTO, ExecutionKind.OBSERVE, AutonomyDecision.ALLOW),
            # 초안(제안)은 PROPOSE 이상
            (Autonomy.OBSERVE_ONLY, ExecutionKind.DRAFT, AutonomyDecision.DENY),
            (Autonomy.PROPOSE, ExecutionKind.DRAFT, AutonomyDecision.ALLOW),
            (Autonomy.EXECUTE_WITH_APPROVAL, ExecutionKind.DRAFT, AutonomyDecision.ALLOW),
            (Autonomy.EXECUTE_AUTO, ExecutionKind.DRAFT, AutonomyDecision.ALLOW),
            # 집행은 등급이 가른다 — 승인필요 vs 자동
            (Autonomy.OBSERVE_ONLY, ExecutionKind.EXECUTE, AutonomyDecision.DENY),
            (Autonomy.PROPOSE, ExecutionKind.EXECUTE, AutonomyDecision.DENY),
            (
                Autonomy.EXECUTE_WITH_APPROVAL,
                ExecutionKind.EXECUTE,
                AutonomyDecision.REQUIRE_APPROVAL,
            ),
            (Autonomy.EXECUTE_AUTO, ExecutionKind.EXECUTE, AutonomyDecision.ALLOW),
        ],
    )
    def test_decision_matrix(
        self, autonomy: Autonomy, kind: ExecutionKind, expected: AutonomyDecision
    ) -> None:
        assert autonomy.decision_for(kind) is expected

    def test_there_are_four_autonomy_levels(self) -> None:
        # 설계서 자율도 4등급. 늘거나 줄면 여기서 잡힌다.
        assert len(list(Autonomy)) == 4


class TestActor:
    def test_carries_id_role_autonomy(self) -> None:
        actor = Actor(
            actor_id=ActorId("owner-001"),
            role=ActorRole.OWNER,
            autonomy=Autonomy.EXECUTE_WITH_APPROVAL,
        )
        assert actor.actor_id == ActorId("owner-001")
        assert actor.role is ActorRole.OWNER

    def test_delegates_execution_decision_to_autonomy(self) -> None:
        actor = Actor(
            actor_id=ActorId("owner-001"),
            role=ActorRole.OWNER,
            autonomy=Autonomy.EXECUTE_WITH_APPROVAL,
        )
        assert actor.decision_for(ExecutionKind.EXECUTE) is AutonomyDecision.REQUIRE_APPROVAL

    def test_is_frozen(self) -> None:
        actor = Actor(
            actor_id=ActorId("owner-001"), role=ActorRole.OWNER, autonomy=Autonomy.EXECUTE_AUTO
        )
        with pytest.raises((AttributeError, TypeError)):
            actor.role = ActorRole.STAFF  # type: ignore[misc]

    def test_system_actor_helper_is_observe_only(self) -> None:
        # patrol 배치가 쓰는 기본 행위자 — 관찰만, 집행 불가.
        actor = Actor.system(ActorId("patrol"))
        assert actor.role is ActorRole.SYSTEM
        assert actor.decision_for(ExecutionKind.EXECUTE) is AutonomyDecision.DENY
