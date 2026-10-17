"""Server-owned operational input; accepted retention is independent of message retention."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime

from src.domain.entities.manager_agent_followup import require_manager_case_for_agent
from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeup, ManagerAgentWakeupKind
from src.domain.entities.manager_case import ManagerCase
from src.domain.entities.manager_conversation import ConversationAccess, _aware
from src.domain.entities.manager_derived_task import (
    DERIVED_TASK_CASE_SOURCE_TYPE,
    DERIVED_TASK_ROLES,
)
from src.domain.entities.manager_intent_acceptance import ManagerAcceptedIntentSnapshot
from src.domain.entities.manager_morning_check import MORNING_CASE_SOURCE_TYPE, MORNING_ROLES
from src.domain.entities.wakeup_commitment import MIN_RECURRENCE_SECONDS
from src.domain.errors import IllegalTransition, PermissionDenied

_INSTRUCTION = "현재 연결 자료를 확인하고 필요한 다음 확인·결과 기록·점주 질문을 준비합니다."
_ROUND_INSTRUCTION = "이번 회차 날짜의 현재 연결 자료를 확인하고 결과 기록·점주 질문을 준비합니다."
_MORNING_INSTRUCTION = (
    "오늘 날짜의 현재 연결 자료(근무표, 마진, 지원사업)를 읽고, "
    "점주가 알아야 할 점은 결과로 기록하거나 질문으로 준비합니다. "
    "직원 연락, 발송, 게시, 지출은 이 점검에서 하지 않습니다."
)
_DERIVED_INSTRUCTION = (
    "이 업무는 점주의 위임 범위 안에서 다른 점검이 열었습니다. 요약과 완료 조건에 맞는 "
    "현재 연결 자료를 읽고, 결과는 기록하거나 점주 질문으로 준비합니다. 위임에 없는 행동은 "
    "하지 않습니다."
)


@dataclass(frozen=True, slots=True)
class ManagerAgentCaseVersionReceipt:
    run_id: str
    case_id: str
    before_version: int
    after_version: int
    terminal: bool
    expires_at: datetime


def receipt_query_date(feature_id: str, reviewed_date: date | None, receipt_date: date) -> date:
    """A staff reply date identifies an event within the reviewed schedule period."""
    if feature_id == "F06":
        return receipt_date
    if reviewed_date is None or (feature_id == "F05" and reviewed_date != receipt_date):
        raise PermissionDenied("receipt date differs from reviewed query condition")
    if feature_id not in {"F03", "F05"}:
        raise PermissionDenied("source has no supported native query feature")
    return reviewed_date


def require_owned_case_version(
    run_id: str,
    case_id: str,
    frozen_version: int,
    current_version: int,
    receipts: tuple[ManagerAgentCaseVersionReceipt, ...],
    *,
    now: datetime,
    finalize_only: bool = False,
) -> None:
    """A changed Case needs a contiguous, unambiguous live receipt chain of this run.

    The terminal receipt authorizes runner END bookkeeping only. It never grants
    another model/tool call, even when a receipt follows its terminal mutation.
    """
    _aware(now, "now")
    if frozen_version < 1 or current_version < frozen_version:
        raise PermissionDenied("operational Case version regressed")
    cursor = frozen_version
    terminal_seen = False
    for receipt in sorted(receipts, key=lambda value: value.before_version):
        if (
            receipt.run_id != run_id
            or receipt.case_id != case_id
            or receipt.expires_at <= now
            or receipt.before_version != cursor
            or receipt.after_version <= cursor
            or terminal_seen
        ):
            raise PermissionDenied("Case changed outside this live run receipt chain")
        cursor = receipt.after_version
        terminal_seen = receipt.terminal
    if cursor != current_version or terminal_seen != finalize_only:
        raise PermissionDenied("Case version or terminal execution authority changed")


@dataclass(frozen=True, slots=True)
class ManagerAgentRoundSource:
    """The exact repeating-responsibility round that opened this run's child Case.

    The accepted snapshot beside it is the parent's original review. It is never relabeled as the
    child's acceptance: the round witness binds parent, epoch, slot and child.
    """

    round_id: str
    snapshot_id: str
    stop_epoch: int
    ordinal: int
    slot_at: datetime
    business_date: date
    child_case_id: str
    commitment_id: str
    key: str
    parent_active: bool
    parent_stop_epoch: int


@dataclass(frozen=True, slots=True)
class ManagerAgentMorningSource:
    """The exact store-day witness that opened this run's child Case.

    No accepted snapshot stands behind it: the source is the store's morning setting, which an
    owner can turn off. A run is current only while that setting is on in the witness's epoch.
    """

    day_id: str
    setting_id: str
    epoch: int
    business_date: date
    child_case_id: str
    key: str
    setting_on: bool
    setting_epoch: int
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class ManagerAgentDerivedSource:
    """The exact witness of the task another operational run opened for this run's child Case.

    No accepted snapshot stands behind it and no human acceptance is claimed: the source is the
    owner's delegation, recorded by policy version, plus the parent Case and run. A run is current
    only while that delegation still grants the action.
    """

    task_id: str
    parent_case_id: str
    parent_run_id: str
    feature_id: str
    work_summary: str
    completion_conditions: tuple[str, ...]
    delegation_action: str
    child_case_id: str
    key: str
    business_date: date
    expires_at: datetime
    delegation_current: bool
    inventory_objective: dict[str, str] | None = None


@dataclass(frozen=True, slots=True)
class ManagerAgentOperationalSource:
    wakeup: ManagerAgentWakeup
    current_case: ManagerCase
    accepted_snapshot: ManagerAcceptedIntentSnapshot | None
    feature_id: str
    business_date: date | None
    source_ref: str
    grant_id: str | None
    retention_policy_ref: str
    grant_readiness: str = "unknown"
    source_retention_expires_at: datetime | None = None
    round: ManagerAgentRoundSource | None = None
    morning: ManagerAgentMorningSource | None = None
    derived: ManagerAgentDerivedSource | None = None

    @property
    def operational_expires_at(self) -> datetime:
        if self.accepted_snapshot is not None:
            return self.accepted_snapshot.expires_at
        if self.source_retention_expires_at is None:
            raise PermissionDenied("informational input has no canonical retained source expiry")
        return self.source_retention_expires_at

    def require_current(
        self, access: ConversationAccess, *, now: datetime, finalize_only: bool = False
    ) -> None:
        value, case, accepted = self.wakeup, self.current_case, self.accepted_snapshot
        if (
            value.kind is ManagerAgentWakeupKind.MESSAGE
            or value.subject_id != case.case_id
            or value.tenant_id != access.tenant_id
            or value.acting_for_actor_id != access.actor_id
            or value.acting_for_role != access.role
            or value.store_id not in access.authorized_store_ids
            or case.tenant_id != value.tenant_id
            or case.store_id != value.store_id
            or case.feature_id != self.feature_id
            or value.prepared_at > now
            or (not finalize_only and now >= value.expires_at)
        ):
            raise PermissionDenied("operational source scope or retention changed")
        if not finalize_only:
            try:
                require_manager_case_for_agent(
                    case, tenant_id=value.tenant_id, store_id=value.store_id
                )
            except IllegalTransition as exc:
                raise PermissionDenied("operational Case is inactive or human owned") from exc
        if self.round is not None:
            self._require_current_round(access, now=now)
        elif self.morning is not None:
            self._require_current_morning(access)
        elif self.derived is not None:
            self._require_current_derived(access)
        elif accepted is not None:
            if (
                accepted.case_id != case.case_id
                or accepted.scope.tenant_id != value.tenant_id
                or accepted.scope.store_id != value.store_id
                or accepted.accepted_by != access.actor_id
                or accepted.expires_at <= now
                or value.expires_at > accepted.expires_at
                or accepted.reviewed_payload.feature_id != self.feature_id
                or case.source_ref != f"accepted-intent:{accepted.snapshot_id}"
                or accepted.retention_policy_ref != self.retention_policy_ref
            ):
                raise PermissionDenied("current accepted operational source changed")
        elif (
            self.feature_id != "F06"
            or self.grant_id is None
            or case.source_type != "grant_deadline"
            or case.source_ref != self.source_ref
        ):
            raise PermissionDenied("source-only input requires an exact deadline alert")
        if not now < self.operational_expires_at or value.expires_at > self.operational_expires_at:
            raise PermissionDenied("canonical operational retention has expired")

    def _require_current_round(self, access: ConversationAccess, *, now: datetime) -> None:
        value, case, accepted, found = (
            self.wakeup,
            self.current_case,
            self.accepted_snapshot,
            self.round,
        )
        if (
            found is None
            or accepted is None
            or value.kind is not ManagerAgentWakeupKind.RESPONSIBILITY_ROUND
            or value.source_id != found.round_id
            or found.child_case_id != case.case_id
            or case.source_type != "manager_native_round"
            or case.source_ref != found.key
            or accepted.snapshot_id != found.snapshot_id
            or accepted.scope.tenant_id != value.tenant_id
            or accepted.scope.store_id != value.store_id
            or accepted.accepted_by != access.actor_id
            or accepted.expires_at <= now
            or value.expires_at > accepted.expires_at
            or accepted.reviewed_payload.feature_id != self.feature_id
            or accepted.retention_policy_ref != self.retention_policy_ref
            or self.business_date != found.business_date
            or not found.parent_active
            or found.parent_stop_epoch != found.stop_epoch
        ):
            raise PermissionDenied("current native round source changed")

    def _require_current_morning(self, access: ConversationAccess) -> None:
        value, case, found = self.wakeup, self.current_case, self.morning
        if (
            found is None
            or self.accepted_snapshot is not None
            or self.round is not None
            or self.derived is not None
            or value.kind is not ManagerAgentWakeupKind.MORNING_CHECK
            or value.source_id != found.day_id
            or found.child_case_id != case.case_id
            or case.source_type != MORNING_CASE_SOURCE_TYPE
            or case.source_ref != found.key
            or access.role not in MORNING_ROLES
            or self.business_date != found.business_date
            or not found.setting_on
            or found.setting_epoch != found.epoch
            or value.expires_at > found.expires_at
        ):
            raise PermissionDenied("current morning check source changed")

    def _require_current_derived(self, access: ConversationAccess) -> None:
        value, case, found = self.wakeup, self.current_case, self.derived
        if (
            found is None
            or self.accepted_snapshot is not None
            or self.round is not None
            or self.morning is not None
            or value.kind is not ManagerAgentWakeupKind.DERIVED_TASK
            or value.source_id != found.task_id
            or found.child_case_id != case.case_id
            or case.source_type != DERIVED_TASK_CASE_SOURCE_TYPE
            or case.source_ref != found.key
            or case.feature_id != found.feature_id
            or access.role not in DERIVED_TASK_ROLES
            or self.business_date != found.business_date
            or value.expires_at > found.expires_at
            or not found.delegation_current
        ):
            raise PermissionDenied("current derived task source changed")

    @property
    def inventory_objective(self) -> dict[str, str] | None:
        if self.derived is not None:
            return self.derived.inventory_objective
        if self.accepted_snapshot is None:
            return None
        goal = (self.accepted_snapshot.reviewed_payload.tool_arguments or {}).get(
            "inventory_objective"
        )
        if not isinstance(goal, dict):
            return None
        return {
            "demand_id": str(goal["inventory_demand_id"]),
            "target_received_quantity": str(goal["inventory_target_quantity"]),
            "received_at_open": str(goal["inventory_received_at_open"]),
            "completion": "verify_received_target_then_complete_case",
        }

    def model_input(self) -> str:
        """Only reviewed operational text and query references reach the model."""
        accepted, derived = self.accepted_snapshot, self.derived
        declaration = (
            (accepted.reviewed_payload.tool_arguments or {}).get("autonomous_declaration", {})
            if accepted
            else {}
        )
        if accepted:
            work_summary = accepted.reviewed_payload.work_summary
        elif derived is not None:
            work_summary = derived.work_summary
        else:
            work_summary = (
                "오늘 아침 매장 점검" if self.morning is not None else "지원사업 마감 확인"
            )
        conditions = (
            list(derived.completion_conditions)
            if derived is not None
            else declaration.get("completion_conditions", [])
        )
        return json.dumps(
            {
                "input_kind": self.wakeup.kind.value,
                "case_id": self.current_case.case_id,
                "feature_id": self.feature_id,
                "work_summary": work_summary,
                "goal_ref": self.current_case.goal_ref,
                "business_date": self.business_date.isoformat() if self.business_date else None,
                "declared_completion_conditions": conditions,
                "inventory_objective": self.inventory_objective,
                "followup_constraints": {
                    "minimum_delay_seconds": MIN_RECURRENCE_SECONDS,
                    "retention_expires_at": self.operational_expires_at.isoformat(),
                },
                **(
                    {
                        "inventory_completion_recovery": {
                            "instruction": (
                                "기존 실행이 입고 배정과 결과 기록을 끝냈습니다. "
                                "업무 종료가 남아 있습니다. "
                                "현재 수요와 실재고를 다시 확인하고 기존 배정을 반복하지 않습니다. "
                                "수요 충족과 보존된 결과를 확인하면 manager_answer로 알린 뒤 "
                                "complete_case로 종료합니다. "
                                "record_result를 다시 만들 필요는 없습니다."
                            ),
                        }
                    }
                    if accepted is not None
                    and self.inventory_objective is not None
                    and f"manager-inventory-completion-recovery:{accepted.snapshot_id}"
                    in self.current_case.evidence_refs
                    else {}
                ),
                "grant_id": self.grant_id,
                "grant_readiness": self.grant_readiness,
                "source_ref": self.source_ref,
                "instruction": (
                    _ROUND_INSTRUCTION
                    if self.round is not None
                    else _MORNING_INSTRUCTION
                    if self.morning is not None
                    else _DERIVED_INSTRUCTION
                    if derived is not None
                    else _INSTRUCTION
                ),
                **(
                    {
                        "round": {
                            "ordinal": self.round.ordinal,
                            "slot_at": self.round.slot_at.isoformat(),
                        }
                    }
                    if self.round is not None
                    else {}
                ),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
