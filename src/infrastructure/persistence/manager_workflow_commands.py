"""Workflow authoring uses the same repository as the GUI, under a live message lease."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.entities.store_workflow_change import requests_activation
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity, RunContext
from src.domain.services.korea_time import KST
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.store_workflow_changes import PostgresStoreWorkflowChanges
from src.infrastructure.persistence.store_workflows import PostgresStoreWorkflowRepository
from src.infrastructure.runtime.store_workflow_evaluator import SyntheticWorkflowEvaluator


def trial_model_receipt(trial: dict[str, Any]) -> dict[str, Any]:
    """Model receipt; full definitions and node outputs remain in the trial ledger/API."""
    return {
        **{
            key: trial[key]
            for key in (
                "trial_id",
                "workflow_id",
                "revision",
                "semantic_digest",
                "input_snapshot",
                "simulation_only",
                "status",
                "business_date",
                "simulation_result",
                "error_code",
            )
        },
        "steps": [
            {key: step[key] for key in ("node_id", "node_type", "ordinal")}
            for step in trial["steps"]
        ],
    }


_NEXT = {
    "changed": "초안에 저장했습니다. 바뀐 내용과 되돌릴 수 있다는 점을 알립니다. 운영 적용은 이번 "
    "메시지가 요청한 경우에만 activate로 진행합니다.",
    "blocked": "저장하지 않았습니다. 막힌 이유를 쉬운 말로 설명하고, 고쳐서 다시 저장할지 그대로 "
    "둘지 묻습니다. 선택지에 그대로 두기를 넣습니다.",
    "save_failed": "화면에서 먼저 바뀌어 저장하지 않았습니다. 최신 내용을 다시 확인할지 묻습니다.",
    "cancelled": "막힌 변경안을 취소했습니다. 업무 방식은 바뀌지 않았습니다.",
    "undone": "변경을 되돌려 이전 내용을 새 초안 버전으로 저장했습니다. 운영 중인 버전은 따로 "
    "바뀌지 않았습니다.",
}
_OUTCOMES = {
    "applied": "changed",
    "blocked": "blocked",
    "save_failed": "save_failed",
    "cancelled": "cancelled",
    "undone": "undone",
}


def change_model_receipt(change: dict[str, Any]) -> dict[str, Any]:
    """Model receipt; the full proposal and every case result stay in the ledger/API."""
    check = change["check"]

    def issues(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {key: item.get(key) for key in ("code", "case_id", "path", "message")} for item in items
        ]

    outcome = _OUTCOMES[change["status"]]
    return {
        "outcome": outcome,
        "change": {
            "change_id": change["change_id"],
            "workflow_id": change["workflow_id"],
            "status": change["status"],
            "summary": change["summary"],
            "draft_revision": change["undo_revision"]
            or change["result_revision"]
            or change["base_draft_revision"],
            "failure_code": change["failure_code"],
            "check": {
                "status": check.get("status"),
                "blocking": issues(check.get("blocking", [])),
                "warnings": issues(check.get("warnings", [])),
            },
        },
        "next": _NEXT[outcome],
    }


class PostgresManagerWorkflowCommands:
    def __init__(
        self,
        wakeups: Any,
        engine: Any,
        *,
        trial_service: Any = None,
        scheduling_configured: bool = False,
        worker_status: Callable[[AuthoringIdentity, str], dict[str, Any]] | None = None,
        decision_available: Callable[[], bool] | None = None,
    ) -> None:
        self._wakeups = wakeups
        self._processing = wakeups._inputs._processing
        self._engine = engine
        self._trials = trial_service
        self._scheduling_configured = scheduling_configured
        self._worker_status = worker_status
        self._decision_available = decision_available

    def _source(self, cur: Any, context: RunContext, access: Any) -> tuple[str, Any]:
        body = self._wakeups.validate_in_transaction(cur, access, context, lock=True)
        run = PostgresManagerAgentMessages._run(
            cur, context.identity.run_id, access.tenant_id, lock=True
        )
        PostgresManagerAgentMessages._require_lease(cur, run, context)
        if context.policy.delegation_policy_ref != "manager-internal-v1":
            raise PermissionDenied("workflow commands require the owner message policy")
        source = cur.execute(
            "SELECT message_id,selected_workflow_id,expected_workflow_revision,workflow_run_id "
            "FROM agent_conversation_messages WHERE tenant_id=%s AND message_id=%s "
            "AND role='user' AND (selected_store_id=%s OR selected_store_id IS NULL) "
            "AND target_case_id IS NULL",
            (
                access.tenant_id,
                context.identity.authority_context["manager_message_id"],
                context.identity.store_id,
            ),
        ).fetchone()
        if source is None:
            raise PermissionDenied("workflow command requires a current store message")
        return body, source

    def _bound(self, context: RunContext) -> tuple[Any, AuthoringIdentity, str, Any, Any]:
        access = self._wakeups.resolve_access(context)
        store = context.identity.store_id
        if store is None or access.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("workflow editing requires current store membership")
        with self._processing._session(access) as cur:
            body, source = self._source(cur, context, access)
        identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, store)
        return access, identity, store, body, source

    def context(self, context: RunContext) -> str:
        access, identity, store, _, source = self._bound(context)
        if source["selected_workflow_id"] is None:
            return ""
        service = self._service(context, access)
        workflow = service.get(identity, store, str(source["selected_workflow_id"]))
        if source["workflow_run_id"]:
            frozen = service.repository.revision(
                identity,
                store,
                str(source["selected_workflow_id"]),
                source["expected_workflow_revision"],
            )
            workflow.update({key: frozen[key] for key in ("definition", "semantic_digest")})
            workflow["title"] = frozen["definition"]["title"]
            workflow["definition_revision"] = source["expected_workflow_revision"]
        return json.dumps(
            {
                "workflow": workflow,
                "message_revision": source["expected_workflow_revision"],
                "requested_run_id": str(source["workflow_run_id"])
                if source["workflow_run_id"]
                else None,
            },
            ensure_ascii=False,
        )

    def _service(self, context: RunContext, access: Any) -> StoreWorkflowService:
        def guard(cur: Any) -> None:
            self._source(cur, context, access)

        return StoreWorkflowService(
            PostgresStoreWorkflowRepository(self._processing._connect, assert_current=guard),
            self._engine.submit if self._engine is not None else None,
            run_reader=self._engine.runs if self._engine is not None else None,
            scheduling_configured=self._scheduling_configured,
            trial_service=self._trials,
            worker_status=self._worker_status,
            evaluator=SyntheticWorkflowEvaluator(),
            changes=PostgresStoreWorkflowChanges(self._processing._connect, assert_current=guard),
            decision_available=self._decision_available,
        )

    def _message_target(
        self, context: RunContext, access: Any, source: Any
    ) -> dict[str, Any] | None:
        """The workflow and revision this message last produced, else the one it selected.

        A message may build on its own durable receipts (create, change sets), never on a
        later GUI edit. The first change set also fixes the active/control baseline that
        activation and control use, so the model never supplies version values.
        """
        store = str(context.identity.store_id)
        identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, store)
        repository = PostgresStoreWorkflowRepository(self._processing._connect)
        with repository._session(identity, store) as cur:
            self._source(cur, context, access)
            cur.execute(
                "SELECT change_id,workflow_id,status,source_message_id,closed_command_id,"
                "base_draft_revision,base_active_revision,base_control_version,"
                "result_revision,undo_revision,created_at,closed_at "
                "FROM store_workflow_change_sets WHERE tenant_id=%s AND store_id=%s "
                "AND (source_message_id=%s AND actor_id=%s OR closed_by=%s)",
                (access.tenant_id, store, source["message_id"], access.actor_id, access.actor_id),
            )
            rows = cur.fetchall()
            created = sorted(
                (row for row in rows if row["source_message_id"] == source["message_id"]),
                key=lambda row: (row["created_at"], str(row["change_id"])),
            )
            # Events are this message's own change sets and its own undo/cancel closings.
            events = [(row["created_at"], row, row["result_revision"]) for row in created]
            for row in rows:
                closed = {
                    self._command_id(source, kind, str(row["change_id"])): kind
                    for kind in ("undo", "cancel")
                }
                kind = closed.get(str(row["closed_command_id"]))
                if kind is not None:
                    revision = row["undo_revision"] if kind == "undo" else None
                    events.append((row["closed_at"], row, revision))
            if events:
                _, latest, produced = max(events, key=lambda event: event[0])
                return {
                    "workflow_id": str(latest["workflow_id"]),
                    "revision": produced or latest["base_draft_revision"],
                    "first": created[0] if created else None,
                    "latest": created[-1] if created else None,
                }
            cur.execute(
                "SELECT receipt FROM store_workflow_commands WHERE tenant_id=%s "
                "AND store_id=%s AND command_id=%s AND actor_id=%s",
                (access.tenant_id, store, self._command_id(source, "create"), access.actor_id),
            )
            own = cur.fetchone()
        if own is not None:
            receipt = own["receipt"]
            return {
                "workflow_id": receipt["workflow_id"],
                "revision": receipt["draft_revision"],
                "first": None,
                "latest": None,
            }
        if source["selected_workflow_id"] is None:
            return None
        return {
            "workflow_id": str(source["selected_workflow_id"]),
            "revision": source["expected_workflow_revision"],
            "first": None,
            "latest": None,
        }

    @staticmethod
    def _command_id(source: Any, action: str, key: str | None = None) -> str:
        suffix = f":{key}" if key is not None else ""
        return str(
            uuid5(NAMESPACE_URL, f"workflow-message:{source['message_id']}:{action}{suffix}")
        )

    def _recent_changes(
        self, service: StoreWorkflowService, identity: AuthoringIdentity, store: str, workflow: str
    ) -> list[dict[str, Any]]:
        return [
            change_model_receipt(change)["change"]
            for change in service.changes(identity, store, workflow)[:3]
        ]

    def command(
        self,
        context: RunContext,
        *,
        action: str,
        source_quote: str | None,
        definition: dict[str, Any] | None,
        tool_call_id: str,
        assert_runnable: Callable[[], None],
        operations: list[dict[str, Any]] | None = None,
        change_id: str | None = None,
        synthetic_inputs: dict[str, Any] | None = None,
        business_date: str | None = None,
        control_action: str | None = None,
    ) -> dict[str, Any]:
        if not tool_call_id.strip() or len(tool_call_id) > 200:
            raise InvalidValue("workflow tools require their injected call identity")
        assert_runnable()
        access, identity, store, body, source = self._bound(context)
        service = self._service(context, access)
        if action in {"read", "status"}:
            target = self._message_target(context, access, source)
            latest_trial = None
            if target and self._trials is not None:
                trials = self._trials.list(identity, store, target["workflow_id"])
                if trials:
                    latest_trial = trial_model_receipt(trials[0])
            return {
                "outcome": "read",
                "workflow": service.get(identity, store, target["workflow_id"]) if target else None,
                "items": [] if target else service.list(identity, store),
                "capabilities": service.capabilities(identity, store),
                "latest_trial": latest_trial,
                "recent_changes": self._recent_changes(
                    service, identity, store, target["workflow_id"]
                )
                if target
                else [],
            }
        if action == "execute":
            if source["workflow_run_id"] is None or self._engine is None:
                raise InvalidValue("실행할 업무 버전을 화면에서 선택해 실행해 주세요.")
            return self._engine.execute(
                context, str(source["workflow_run_id"]), assert_runnable=assert_runnable
            )
        if action not in {"create", "edit", "undo", "cancel", "trial", "activate", "control"}:
            raise InvalidValue("지원하지 않는 업무 명령입니다.")
        if (
            not isinstance(source_quote, str)
            or not source_quote.strip()
            or len(source_quote.encode()) > 2000
            or source_quote.strip() not in body
        ):
            raise InvalidValue("이번 사용자 요청의 원문을 확인할 수 없습니다.")
        if source["workflow_run_id"] is not None:
            raise PermissionDenied("an execution request cannot change its frozen workflow")
        if action == "create":
            if source["selected_workflow_id"] is not None:
                raise InvalidValue("선택한 업무는 edit 수정 연산으로 바꿉니다.")
            if definition is None:
                raise InvalidValue("새 업무의 정의가 필요합니다.")
            saved = service.create(
                identity,
                store,
                command_id=self._command_id(source, "create"),
                definition=definition,
            )
            assert_runnable()
            return {"outcome": "saved", "workflow": saved}
        target = self._message_target(context, access, source)
        if target is None:
            raise InvalidValue("수정할 업무를 화면에서 선택하거나 먼저 만들어 주세요.")
        workflow_id, revision = target["workflow_id"], target["revision"]
        if action == "edit":
            if operations is None:
                raise InvalidValue("수정 연산이 필요합니다.")
            try:
                encoded = json.dumps(operations, sort_keys=True, ensure_ascii=False)
            except (TypeError, ValueError) as exc:
                raise InvalidValue("수정 연산이 올바르지 않습니다.") from exc
            change = service.change(
                identity,
                store,
                workflow_id,
                command_id=self._command_id(
                    source, "edit", hashlib.sha256(encoded.encode()).hexdigest()
                ),
                operations=operations,
                business_date=datetime.now(KST).date(),
                origin="manager",
                source_message_id=str(source["message_id"]),
                expected_draft_revision=revision,
            )
            assert_runnable()
            return change_model_receipt(change)
        if action in {"undo", "cancel"}:
            wanted = "applied" if action == "undo" else "blocked"
            if change_id is None:
                change_id = next(
                    (
                        change["change_id"]
                        for change in service.changes(identity, store, workflow_id)
                        if change["status"] == wanted
                    ),
                    None,
                )
            if change_id is None:
                raise InvalidValue(
                    "되돌릴 변경안이 없습니다." if action == "undo" else "취소할 변경안이 없습니다."
                )
            handler = service.undo_change if action == "undo" else service.cancel_change
            change = handler(
                identity,
                store,
                workflow_id,
                change_id,
                command_id=self._command_id(source, action, change_id),
            )
            assert_runnable()
            return change_model_receipt(change)
        if action == "trial":
            if self._trials is None:
                raise InvalidValue("시험 실행기가 연결되지 않았습니다.")
            if synthetic_inputs is None or business_date is None:
                raise InvalidValue("합성 시험 입력과 영업일이 필요합니다.")
            trial = self._trials.submit(
                identity,
                store,
                workflow_id,
                command_id=self._command_id(source, "trial"),
                draft_revision=revision,
                synthetic_inputs=synthetic_inputs,
                business_date=business_date,
                assert_current=lambda cur: self._source(cur, context, access),
            )
            assert_runnable()
            return {
                "outcome": "trial",
                "simulation_only": True,
                "trial": trial_model_receipt(trial),
            }
        latest, first = target["latest"], target["first"]
        if action == "activate":
            if not requests_activation(source_quote):
                raise InvalidValue(
                    "이번 메시지에 운영 적용 요청이 없습니다. 적용할지 점주에게 먼저 묻습니다."
                )
            if latest is not None and latest["status"] in {"blocked", "cancelled"}:
                raise InvalidValue("막힌 변경안이 있어 운영에 적용하지 않았습니다.")
            if latest is not None and latest["status"] == "save_failed":
                raise InvalidValue("이번 요청의 변경을 저장하지 못해 운영에 적용하지 않았습니다.")
        # The baseline is the state when this message first changed the workflow; with no
        # change set it is the current head, still guarded by the draft revision CAS.
        if first is not None:
            expected_active, expected_control = (
                first["base_active_revision"],
                first["base_control_version"],
            )
        else:
            head = service.get(identity, store, workflow_id)
            expected_active, expected_control = head["active_revision"], head["control_version"]
        if action == "activate":
            saved = service.activate(
                identity,
                store,
                workflow_id,
                command_id=self._command_id(source, "activate"),
                draft_revision=revision,
                expected_active_revision=expected_active,
                expected_control_version=expected_control,
            )
        else:
            saved = service.control(
                identity,
                store,
                workflow_id,
                command_id=self._command_id(source, "control"),
                action=control_action or "",
                expected_active_revision=expected_active,
                expected_control_version=expected_control,
                expected_draft_revision=revision,
            )
        assert_runnable()
        if action != "activate":
            return {"outcome": "controlled", "workflow": saved}
        # Applying is allowed; what the owner must hear about the live run travels with it.
        receipt: dict[str, Any] = {"outcome": "activated", "workflow": saved}
        notices = service.decision_notices(saved["definition"])
        if notices:
            receipt["notices"] = notices
        return receipt
