"""매니저의 업무 선언과 접수 결과. 실행은 현재 위임과 업무 범위로 제한합니다."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from src.domain.entities.manager_intent import ManagerIntentDraft
from src.domain.entities.manager_intent_acceptance import ManagerIntentCommandReceipt
from src.domain.entities.manager_recurring_intent import ManagerResponsibilitySchedule
from src.domain.entities.manager_responsibility import ManagerContractConflict, _aware, _uuid
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import InvalidValue
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES


class AutonomousIntentKind(StrEnum):
    TASK = "task"
    RESPONSIBILITY = "responsibility"
    CHECK = "check"


@dataclass(frozen=True, slots=True)
class AutonomousIntentDeclaration:
    kind: AutonomousIntentKind
    feature_id: str
    work_summary: str
    due_at: datetime | None = None
    schedule: ManagerResponsibilitySchedule | None = None
    completion_conditions: tuple[str, ...] = ()
    business_date: date | None = None
    inventory_demand_id: str | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.kind, AutonomousIntentKind)
            or self.feature_id not in MANAGER_WORKLOAD_ROUTES
        ):
            raise InvalidValue("proposal requires a supported kind and business feature")
        if not isinstance(self.work_summary, str) or not self.work_summary.strip():
            raise InvalidValue("proposal requires an explicit work summary")
        object.__setattr__(
            self,
            "work_summary",
            normalize_summary_body(mask_identity_in_model_text(self.work_summary)),
        )
        if len(self.work_summary) > 2000:
            raise InvalidValue("proposal summary exceeds its bounded size")
        if self.due_at is not None:
            _aware(self.due_at, "proposal due_at")
        if self.kind is AutonomousIntentKind.CHECK and self.due_at is None:
            raise InvalidValue("a check requires its explicit reviewed time")
        if self.kind is AutonomousIntentKind.RESPONSIBILITY:
            if (
                not isinstance(self.schedule, ManagerResponsibilitySchedule)
                or self.due_at is not None
            ):
                raise InvalidValue("recurring work requires its finite reviewed schedule")
        elif self.schedule is not None:
            raise InvalidValue("only recurring work carries a recurrence schedule")
        if (
            not isinstance(self.completion_conditions, tuple)
            or len(self.completion_conditions) > 20
            or any(
                not isinstance(value, str) or not value.strip() or len(value) > 1000
                for value in self.completion_conditions
            )
        ):
            raise InvalidValue("completion conditions must be a bounded immutable tuple")
        if self.business_date is not None and (
            type(self.business_date) is not date or self.feature_id not in {"F03", "F05"}
        ):
            raise InvalidValue("business date is a canonical read condition for staffing or margin")
        if self.inventory_demand_id is not None:
            _uuid(self.inventory_demand_id, "inventory demand objective")
            if (
                self.kind is not AutonomousIntentKind.TASK
                or self.feature_id != "F07"
                or self.completion_conditions
            ):
                raise InvalidValue("inventory target requires an F07 task with ledger completion")
        object.__setattr__(
            self,
            "completion_conditions",
            tuple(
                normalize_summary_body(mask_identity_in_model_text(value))
                for value in self.completion_conditions
            ),
        )


@dataclass(frozen=True, slots=True)
class ManagerGoalProposal:
    """제안한 초안 묶음. 위임 근거로 접수했으면 영수증이, 아니면 접수하지 않은 이유가 붙는다."""

    goal_id: str | None
    title: str | None
    drafts: tuple[ManagerIntentDraft, ...]
    acceptance: ManagerIntentCommandReceipt | None = None
    acceptance_refusal: str | None = None

    def __post_init__(self) -> None:
        if self.goal_id is not None:
            _uuid(self.goal_id, "goal_id")
            if not isinstance(self.title, str) or not self.title.strip():
                raise InvalidValue("goal requires an explicit reviewed title")
        elif self.title is not None:
            raise InvalidValue("ungrouped work cannot claim a goal title")
        if not isinstance(self.drafts, tuple) or not 1 <= len(self.drafts) <= 20:
            raise InvalidValue("proposal requires one to twenty review drafts")
        if len({draft.intent_id for draft in self.drafts}) != len(self.drafts):
            raise InvalidValue("proposal draft IDs must be unique")


@dataclass(frozen=True, slots=True)
class ManagerIntentPrivateReviewDetails:
    """Read metadata stays outside the exact serialized draft/snapshot review contract."""

    goal_title: str | None = None
    declared_completion_conditions: tuple[str, ...] | None = None


def require_complete_goal_review(required: tuple[str, ...], reviewed: tuple[str, ...]) -> None:
    if (
        not required
        or len(set(required)) != len(required)
        or set(required) != set(reviewed)
        or len(set(reviewed)) != len(reviewed)
    ):
        raise ManagerContractConflict("goal acceptance requires every exact reviewed declaration")


def require_declaration_retention(
    *,
    due_at: datetime | None,
    schedule: ManagerResponsibilitySchedule | None,
    accepted_at: datetime,
    expires_at: datetime,
) -> None:
    if (due_at is not None and due_at >= expires_at) or (
        schedule is not None and not accepted_at < schedule.ends_at <= expires_at
    ):
        raise ManagerContractConflict("operational retention cannot cover the reviewed declaration")
