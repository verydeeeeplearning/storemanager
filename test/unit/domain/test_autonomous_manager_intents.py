"""사람 검토 전의 목표 묶음은 권한이나 실행 완료가 아닙니다."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
    require_complete_goal_review,
    require_declaration_retention,
)
from src.domain.entities.manager_recurring_intent import (
    ManagerResponsibilitySchedule,
    ResponsibilityRestartMode,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue

NOW = datetime(2026, 10, 9, tzinfo=UTC)


def test_typed_inventory_task_has_a_machine_verifiable_target_without_free_text_conditions():
    target = "11111111-1111-4111-8111-111111111111"
    item = AutonomousIntentDeclaration(
        AutonomousIntentKind.TASK,
        "F07",
        "필요 입고 충족",
        inventory_demand_id=target,
    )
    assert item.inventory_demand_id == target
    for feature, conditions in [("F05", ()), ("F07", ("점주 확인",))]:
        with pytest.raises(InvalidValue):
            AutonomousIntentDeclaration(
                AutonomousIntentKind.TASK,
                feature,
                "입고 충족",
                inventory_demand_id=target,
                completion_conditions=conditions,
            )


def test_work_summary_is_masked_before_it_can_be_reviewed_or_saved() -> None:
    item = AutonomousIntentDeclaration(AutonomousIntentKind.TASK, "F05", "마진 확인 123-45-67890")
    assert "123-45-67890" not in item.work_summary


def test_recurring_declaration_requires_a_finite_reviewed_schedule() -> None:
    with pytest.raises(InvalidValue):
        AutonomousIntentDeclaration(AutonomousIntentKind.RESPONSIBILITY, "F05", "매일 확인")
    schedule = ManagerResponsibilitySchedule(
        NOW, NOW + timedelta(days=7), 86400, ResponsibilityRestartMode.LATEST_ONLY
    )
    item = AutonomousIntentDeclaration(
        AutonomousIntentKind.RESPONSIBILITY, "F05", "매일 확인", schedule=schedule
    )
    assert item.schedule == schedule


def test_check_declaration_requires_its_explicit_time() -> None:
    with pytest.raises(InvalidValue):
        AutonomousIntentDeclaration(AutonomousIntentKind.CHECK, "F03", "응답 확인")
    item = AutonomousIntentDeclaration(AutonomousIntentKind.CHECK, "F03", "응답 확인", due_at=NOW)
    assert item.due_at == NOW


def test_goal_cannot_be_partly_accepted_or_contain_unreviewed_extra_work() -> None:
    with pytest.raises(ManagerContractConflict):
        require_complete_goal_review(("draft-1", "draft-2"), ("draft-1",))
    with pytest.raises(ManagerContractConflict):
        require_complete_goal_review(("draft-1",), ("draft-1", "draft-2"))
    require_complete_goal_review(("draft-1", "draft-2"), ("draft-2", "draft-1"))


def test_acceptance_retention_must_cover_the_real_reviewed_future_schedule_and_check() -> None:
    schedule = ManagerResponsibilitySchedule(
        NOW, NOW + timedelta(days=7), 86400, ResponsibilityRestartMode.LATEST_ONLY
    )
    with pytest.raises(ManagerContractConflict):
        require_declaration_retention(
            due_at=None,
            schedule=schedule,
            accepted_at=NOW,
            expires_at=NOW + timedelta(days=1),
        )
    with pytest.raises(ManagerContractConflict):
        require_declaration_retention(
            due_at=NOW + timedelta(days=2),
            schedule=None,
            accepted_at=NOW,
            expires_at=NOW + timedelta(days=1),
        )
    require_declaration_retention(
        due_at=None,
        schedule=schedule,
        accepted_at=NOW,
        expires_at=NOW + timedelta(days=7),
    )


@pytest.mark.parametrize("feature", ["F01", "F10", "unregistered"])
def test_proposal_does_not_choose_an_unregistered_business_capability(feature: str) -> None:
    with pytest.raises(InvalidValue):
        AutonomousIntentDeclaration(AutonomousIntentKind.TASK, feature, "업무")
