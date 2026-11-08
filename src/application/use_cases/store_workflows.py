"""Shared authoring service; a successful execution receipt requires an actual runtime."""

from __future__ import annotations

import builtins
from collections.abc import Callable
from copy import deepcopy
from datetime import date
from typing import TYPE_CHECKING, Any
from uuid import UUID

from src.domain.entities.store_workflow import (
    NODE_LABELS,
    NODE_PARAMETERS,
    WorkflowConflict,
    WorkflowDefinition,
    WorkflowUnavailable,
    validate_layout,
)
from src.domain.entities.store_workflow_change import CHANGE_ORIGINS, change_outcome
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity
from src.domain.services.store_workflow_checks import (
    CaseOutcome,
    assess_standard_cases,
    decision_availability_warnings,
    standard_cases,
)
from src.domain.services.store_workflow_edits import apply_edits

if TYPE_CHECKING:
    from src.domain.interfaces.ports import (
        StoreWorkflowChangesPort,
        StoreWorkflowEvaluatorPort,
        StoreWorkflowRepositoryPort,
        StoreWorkflowTrialsPort,
    )

RunSubmitter = Callable[[AuthoringIdentity, str, dict[str, Any], str], dict[str, Any]]
RunReader = Callable[[AuthoringIdentity, str, str], list[dict[str, Any]]]


def _uuid(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidValue("업무와 명령의 식별자를 확인해 주세요.") from exc


def _revision(value: Any, *, nullable: bool = False) -> None:
    if nullable and value is None:
        return
    if type(value) is not int or value < 1:
        raise InvalidValue("저장된 업무 버전을 확인해 주세요.")


def _business_day(value: Any) -> date:
    try:
        day = date.fromisoformat(value) if isinstance(value, str) else value
        if type(day) is not date:
            raise ValueError
    except (ValueError, TypeError) as exc:
        raise InvalidValue("점검할 영업일을 YYYY-MM-DD로 입력해 주세요.") from exc
    return day


class StoreWorkflowService:
    def __init__(
        self,
        repository: StoreWorkflowRepositoryPort,
        run_submitter: RunSubmitter | None = None,
        *,
        run_reader: RunReader | None = None,
        scheduling_configured: bool = False,
        trial_service: StoreWorkflowTrialsPort | None = None,
        worker_status: Callable[[AuthoringIdentity, str], dict[str, Any]] | None = None,
        evaluator: StoreWorkflowEvaluatorPort | None = None,
        changes: StoreWorkflowChangesPort | None = None,
        decision_available: Callable[[], bool] | None = None,
    ) -> None:
        self.repository = repository
        self.run_submitter = run_submitter
        self.run_reader = run_reader
        self.scheduling_configured = scheduling_configured
        self.trial_service = trial_service
        self.worker_status = worker_status
        self.evaluator = evaluator
        self.change_ledger = changes
        self.decision_available = decision_available

    def _decisions_available(self) -> bool:
        # Unwired means unknown; the engine without a Decision port withholds, so warn.
        return self.decision_available is not None and self.decision_available() is True

    def decision_notices(self, definition: dict[str, Any]) -> builtins.list[dict[str, Any]]:
        """Owner notices for applying this definition while Decision is unavailable."""
        return decision_availability_warnings(
            WorkflowDefinition.from_dict(definition),
            decision_available=self._decisions_available(),
        )

    @staticmethod
    def _scope(identity: AuthoringIdentity, store_id: str) -> str:
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("업무 방식을 관리할 권한이 없습니다.")
        return _uuid(store_id)

    def list(self, identity: AuthoringIdentity, store_id: str) -> list[dict[str, Any]]:
        return self.repository.page(identity, self._scope(identity, store_id))

    def get(self, identity: AuthoringIdentity, store_id: str, workflow_id: str) -> dict[str, Any]:
        return self.repository.get(identity, self._scope(identity, store_id), _uuid(workflow_id))

    def get_active(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> dict[str, Any]:
        workflow = self.repository.get(
            identity, self._scope(identity, store_id), _uuid(workflow_id), active=True
        )
        if workflow["state"] != "active":
            raise WorkflowConflict("현재 적용 중인 업무 방식이 아닙니다.")
        return workflow

    def capabilities(self, identity: AuthoringIdentity, store_id: str) -> dict[str, Any]:
        # Even catalog access verifies current membership through the repository.
        self.repository.page(identity, self._scope(identity, store_id))
        return {
            "schema_version": 1,
            "node_types": [
                {"type": kind, "label": NODE_LABELS[kind], "parameters": dict(parameters)}
                for kind, parameters in NODE_PARAMETERS.items()
            ],
            "unsupported": ["payment", "purchase", "external_message", "arbitrary_code", "loop"],
            "execution_configured": self.run_submitter is not None,
            "scheduling_configured": self.scheduling_configured,
            "trials_configured": self.trial_service is not None,
            "checks_configured": self.evaluator is not None,
            "change_sets_configured": self.change_ledger is not None,
            "decision_available": self._decisions_available(),
            "execution_worker": self.worker_status(identity, store_id)
            if self.worker_status
            else {"status": "unconfigured"},
        }

    def _command(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str | None,
        command_id: str,
        operation: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return self.repository.command(
            identity,
            self._scope(identity, store_id),
            None if workflow_id is None else _uuid(workflow_id),
            command_id=_uuid(command_id),
            operation=operation,
            payload=payload,
        )

    def create(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        *,
        command_id: str,
        definition: dict[str, Any],
        layout: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        parsed = WorkflowDefinition.from_dict(definition)
        positions = validate_layout(layout if layout is not None else {"positions": []}, parsed)
        return self._command(
            identity,
            store_id,
            None,
            command_id,
            "create",
            {"definition": parsed.to_dict(), "layout": positions},
        )

    def save_draft(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        expected_revision: int,
        definition: dict[str, Any],
    ) -> dict[str, Any]:
        _revision(expected_revision)
        parsed = WorkflowDefinition.from_dict(definition)
        return self._command(
            identity,
            store_id,
            workflow_id,
            command_id,
            "draft",
            {"expected_revision": expected_revision, "definition": parsed.to_dict()},
        )

    def save_layout(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        expected_revision: int,
        layout: dict[str, Any],
    ) -> dict[str, Any]:
        _revision(expected_revision)
        # Validation is repeated against the locked current draft in the repository.
        return self._command(
            identity,
            store_id,
            workflow_id,
            command_id,
            "layout",
            {"expected_revision": expected_revision, "layout": layout},
        )

    def validate(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str, *, draft_revision: int
    ) -> dict[str, Any]:
        _revision(draft_revision)
        workflow = self.get(identity, store_id, workflow_id)
        if workflow["draft_revision"] != draft_revision:
            raise WorkflowConflict("업무 방식이 바뀌었습니다. 최신 버전을 다시 확인해 주세요.")
        return {
            **workflow["validation"],
            "draft_revision": draft_revision,
            "semantic_digest": workflow["semantic_digest"],
            "capability_version": 1,
        }

    def _at_revision(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str, draft_revision: int
    ) -> dict[str, Any]:
        workflow = self.get(identity, store_id, workflow_id)
        if workflow["draft_revision"] != draft_revision:
            immutable = self.repository.revision(identity, store_id, workflow_id, draft_revision)
            definition = WorkflowDefinition.from_dict(immutable["definition"])
            workflow.update(
                draft_revision=draft_revision,
                definition=definition.to_dict(),
                semantic_digest=immutable["semantic_digest"],
                validation=definition.validation(),
                title=definition.payload["title"],
            )
        return workflow

    def _checked(self, definition: WorkflowDefinition, day: date) -> dict[str, Any]:
        if self.evaluator is None:
            raise WorkflowUnavailable("표준 점검 실행기가 연결되지 않았습니다.")
        cases = standard_cases(definition) if definition.validation()["valid"] else ()
        outcomes: dict[str, CaseOutcome] = {}
        for case in cases:
            try:
                raw = self.evaluator.evaluate(
                    definition.to_dict(),
                    synthetic_inputs=dict(case.synthetic_inputs),
                    business_date=day,
                )
                outcomes[case.case_id] = CaseOutcome(
                    status=raw["status"],
                    branches=dict(raw.get("branches") or {}),
                    error_code=raw.get("error_code"),
                )
            except Exception as exc:
                # One broken case must still produce a report that blocks the change.
                outcomes[case.case_id] = CaseOutcome("failed", {}, type(exc).__name__)
        return {
            **assess_standard_cases(
                definition, cases, outcomes, decision_available=self._decisions_available()
            ),
            "business_date": day.isoformat(),
        }

    def check(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        draft_revision: int,
        business_date: str | date,
    ) -> dict[str, Any]:
        """Run the server-generated standard cases; nothing is stored or executed live."""
        _revision(draft_revision)
        workflow = self._at_revision(identity, store_id, workflow_id, draft_revision)
        report = self._checked(
            WorkflowDefinition.from_dict(workflow["definition"]), _business_day(business_date)
        )
        return {**report, "draft_revision": draft_revision}

    def _ledger(self) -> StoreWorkflowChangesPort:
        if self.change_ledger is None:
            raise WorkflowUnavailable("변경안 기록이 연결되지 않았습니다.")
        return self.change_ledger

    def change(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        operations: builtins.list[dict[str, Any]],
        business_date: str | date,
        origin: str,
        source_message_id: str | None = None,
        expected_draft_revision: int | None = None,
    ) -> dict[str, Any]:
        """Edit, check and record in that order; only a passing check saves the draft.

        With ``expected_draft_revision`` the edit applies to the revision the owner saw; the
        ledger then records a save failure if a later edit already moved the draft.
        """
        if origin not in CHANGE_ORIGINS:
            raise InvalidValue("변경 요청의 출처를 확인해 주세요.")
        _revision(expected_draft_revision, nullable=True)
        workflow = self.get(identity, store_id, workflow_id)
        ledger = self._ledger()
        day = _business_day(business_date)
        scope, target = self._scope(identity, store_id), _uuid(workflow_id)
        command = _uuid(command_id)
        source = None if source_message_id is None else _uuid(source_message_id)
        # A retried command returns its first receipt even after its own edit moved the draft.
        prior = ledger.replay(
            identity,
            scope,
            target,
            command_id=command,
            origin=origin,
            source_message_id=source,
            operations=operations,
        )
        if prior is not None:
            return prior
        if expected_draft_revision is not None:
            workflow = self._at_revision(identity, store_id, workflow_id, expected_draft_revision)
        proposed, summary = apply_edits(
            WorkflowDefinition.from_dict(workflow["definition"]), operations
        )
        report = self._checked(proposed, day)
        return ledger.record(
            identity,
            scope,
            target,
            command_id=command,
            origin=origin,
            source_message_id=source,
            base_draft_revision=workflow["draft_revision"],
            operations=deepcopy(operations),
            summary=summary,
            proposed_definition=proposed.to_dict(),
            check_report=report,
            outcome=change_outcome(report),
        )

    def cancel_change(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        change_id: str,
        *,
        command_id: str,
    ) -> dict[str, Any]:
        return self._ledger().cancel(
            identity,
            self._scope(identity, store_id),
            _uuid(workflow_id),
            _uuid(change_id),
            command_id=_uuid(command_id),
        )

    def undo_change(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        change_id: str,
        *,
        command_id: str,
    ) -> dict[str, Any]:
        return self._ledger().undo(
            identity,
            self._scope(identity, store_id),
            _uuid(workflow_id),
            _uuid(change_id),
            command_id=_uuid(command_id),
        )

    def changes(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> builtins.list[dict[str, Any]]:
        return self._ledger().list(identity, self._scope(identity, store_id), _uuid(workflow_id))

    def activate(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        draft_revision: int,
        expected_active_revision: int | None,
        expected_control_version: int,
    ) -> dict[str, Any]:
        _revision(draft_revision)
        _revision(expected_active_revision, nullable=True)
        if type(expected_control_version) is not int or expected_control_version < 0:
            raise InvalidValue("현재 운영 상태의 버전을 확인해 주세요.")
        return self._command(
            identity,
            store_id,
            workflow_id,
            command_id,
            "activate",
            {
                "draft_revision": draft_revision,
                "expected_active_revision": expected_active_revision,
                "expected_control_version": expected_control_version,
                "scheduling_configured": self.scheduling_configured,
            },
        )

    def control(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        expected_active_revision: int | None,
        action: str,
        expected_control_version: int,
        expected_draft_revision: int | None = None,
    ) -> dict[str, Any]:
        _revision(expected_active_revision, nullable=True)
        _revision(expected_draft_revision, nullable=True)
        if type(expected_control_version) is not int or expected_control_version < 0:
            raise InvalidValue("현재 운영 상태의 버전을 확인해 주세요.")
        if action not in {"pause", "resume", "stop"}:
            raise InvalidValue("지원하는 제어는 일시 중지·재개·중지입니다.")
        return self._command(
            identity,
            store_id,
            workflow_id,
            command_id,
            "control",
            {
                "expected_active_revision": expected_active_revision,
                "action": action,
                "expected_control_version": expected_control_version,
                **(
                    {"expected_draft_revision": expected_draft_revision}
                    if expected_draft_revision is not None
                    else {}
                ),
                "scheduling_configured": self.scheduling_configured,
            },
        )

    def revisions(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> builtins.list[dict[str, Any]]:
        return self.repository.revisions(
            identity, self._scope(identity, store_id), _uuid(workflow_id)
        )

    def trials(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> builtins.list[dict[str, Any]]:
        self.get(identity, store_id, workflow_id)
        if self.trial_service is None:
            raise WorkflowUnavailable("모의 실행이 연결되지 않았습니다.")
        return self.trial_service.list(identity, store_id, workflow_id)

    def submit_trial(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        draft_revision: int,
        synthetic_inputs: dict[str, Any],
        business_date: str | date,
    ) -> dict[str, Any]:
        self.get(identity, store_id, workflow_id)
        _revision(draft_revision)
        if self.trial_service is None:
            raise WorkflowUnavailable("모의 실행이 연결되지 않았습니다.")
        return self.trial_service.submit(
            identity,
            store_id,
            workflow_id,
            command_id=_uuid(command_id),
            draft_revision=draft_revision,
            synthetic_inputs=synthetic_inputs,
            business_date=business_date,
        )

    def runs(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> builtins.list[dict[str, Any]]:
        self.get(identity, store_id, workflow_id)
        if self.run_reader is None:
            raise WorkflowUnavailable("실행 내역 조회가 연결되지 않았습니다.")
        return self.run_reader(identity, store_id, workflow_id)

    def submit_run(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        draft_revision: int,
    ) -> dict[str, Any]:
        _revision(draft_revision)
        workflow = self._at_revision(identity, store_id, workflow_id, draft_revision)
        if not workflow["validation"]["valid"]:
            raise InvalidValue("업무 연결과 결과 확인 단계를 먼저 완성해 주세요.")
        if self.run_submitter is None:
            raise WorkflowUnavailable("실제 업무 실행기가 연결되지 않았습니다.")
        # The runtime replays accepted commands before checking today's head and stop state.
        return self.run_submitter(identity, store_id, workflow, _uuid(command_id))
