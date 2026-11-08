"""Autonomous answers commit through the existing private publication owner."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any, cast
from uuid import NAMESPACE_URL, uuid5

from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.entities.manager_conversation import (
    ConversationAccess,
    ConversationMessage,
    MessageProcessingReceipt,
    MessageProcessingStatus,
    claim_message_processing,
    fail_message_processing,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.entities.store_workflow import WorkflowConflict
from src.domain.errors import InvalidValue, PermissionDenied, RunStopRequested
from src.domain.interfaces.ports import ManagerAgentMessagesPort, RunContext
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.kernel.run_state_store import _to_state
from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.wakeup_claim_repository import db_now

_STORE_QUESTION = "어느 매장을 확인할까요? 매장을 선택한 뒤 다시 말씀해 주세요."


class PostgresManagerAgentMessages(ManagerAgentMessagesPort):
    def __init__(self, wakeups: PostgresManagerAgentWakeups) -> None:
        self._wakeups = wakeups
        self._processing = wakeups._inputs._processing

    @staticmethod
    def _context(row: Any) -> RunContext:
        state = _to_state(dict(row))
        if state.policy is None:
            raise PermissionDenied("manager binding has no frozen policy")
        return RunContext(
            identity=state.identity,
            policy=state.policy,
            control=state.control,
            capability=state.capability,
            run_version=state.run_version,
            lease_owner=row["lease_owner"],
            workflow=state.workflow,
        )

    @staticmethod
    def _run(cur: Any, run_id: str, tenant_id: str, *, lock: bool = False) -> Any:
        cur.execute(
            "SELECT * FROM graph_runs WHERE tenant_id=%s AND run_id=%s AND capability='mgr01'"
            + (" FOR UPDATE" if lock else ""),
            (tenant_id, run_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("manager graph run is unavailable")
        return row

    @staticmethod
    def _require_lease(
        cur: Any, row: Any, context: RunContext, *, allow_stopped: bool = False
    ) -> None:
        if row["stop_requested_at"] is not None and not allow_stopped:
            raise RunStopRequested("manager run was stopped before publication")
        if (
            type(context.run_version) is not int
            or row["run_version"] != context.run_version
            or not context.lease_owner
            or row["lease_owner"] != context.lease_owner
            or row["lease_expires_at"] is None
            or row["lease_expires_at"] <= db_now(cur)
            or row["status"] in TERMINAL_STATES
        ):
            raise VersionUnavailable("manager publication requires its current live run lease")

    def bound_run(self, message_id: str, access: ConversationAccess) -> str | None:
        with self._processing._session(access) as cur:
            cur.execute(
                "SELECT run_id FROM agent_manager_wakeups WHERE tenant_id=%s AND message_id=%s",
                (access.tenant_id, message_id),
            )
            binding = cur.fetchone()
            if binding is None:
                return None
            run_id = str(binding["run_id"])
            context = self._context(self._run(cur, run_id, access.tenant_id))
            self._wakeups.validate_in_transaction(cur, access, context)
            return run_id

    def run_state(self, run_id: str, access: ConversationAccess) -> str:
        with self._processing._session(access) as cur:
            row = self._run(cur, run_id, access.tenant_id)
            self._wakeups.validate_in_transaction(cur, access, self._context(row))
            return str(row["status"])

    def assert_run_lease(self, context: RunContext) -> None:
        access = self._wakeups.resolve_access(context)
        with self._processing._session(access) as cur:
            self._wakeups.validate_in_transaction(cur, access, context)
            self._require_lease(
                cur, self._run(cur, context.identity.run_id, access.tenant_id), context
            )

    def published_answer(self, context: RunContext) -> str | None:
        access = self._wakeups.resolve_access(context)
        with self._processing._session(access) as cur:
            self._wakeups.validate_in_transaction(cur, access, context)
            message_id = str(context.identity.authority_context["manager_message_id"])
            row = self._published(cur, access.tenant_id, message_id)
            if row is None:
                return None
            if row["kind"] != "answer" or str(row["run_id"]) != context.identity.run_id:
                raise PermissionDenied("manager answer does not belong to this graph run")
            return str(row["result_message_id"])

    @staticmethod
    def _published(cur: Any, tenant_id: str, message_id: str) -> Any:
        cur.execute(
            "SELECT * FROM agent_manager_message_publications WHERE tenant_id=%s "
            "AND source_message_id=%s",
            (tenant_id, message_id),
        )
        return cur.fetchone()

    def _settlement_claim(
        self, cur: Any, receipt: MessageProcessingReceipt, *, owner: str
    ) -> MessageProcessingReceipt:
        now = db_now(cur)
        if (
            receipt.status is MessageProcessingStatus.PROCESSING
            and receipt.lease_until is not None
            and now < receipt.lease_until
        ):
            return receipt
        # This transfers an already-created run's result, not another inference
        # attempt. The graph's live lease/stop/version is the settlement authority.
        claimed = claim_message_processing(
            receipt, owner=owner, now=now, lease_seconds=30, max_attempts=receipt.attempts + 1
        )
        return self._processing._persist_processing(cur, claimed)

    def _require_workflow_result(
        self, cur: Any, access: ConversationAccess, context: RunContext, message_id: str
    ) -> None:
        cur.execute(
            "SELECT selected_store_id,workflow_run_id FROM agent_conversation_messages "
            "WHERE tenant_id=%s AND message_id=%s",
            (access.tenant_id, message_id),
        )
        source = cur.fetchone()
        if source is None or source["workflow_run_id"] is None:
            return
        store_id = str(source["selected_store_id"])
        scope = ManagerWorkScope(access.tenant_id, store_id)
        identity = ProductIdentity(
            access.tenant_id, access.actor_id, cast(ProductRole, access.role), store_id
        )
        metadata = PostgresManagerRepositoryAccess(self._processing._connect)
        actor = metadata.resolve_human(identity, scope=scope)
        metadata.bind_in_transaction(cur, scope, actor)
        cur.execute(
            "SELECT status,agent_run_id FROM store_workflow_runs WHERE tenant_id=%s "
            "AND store_id=%s AND run_id=%s AND requested_by=%s FOR SHARE",
            (access.tenant_id, store_id, source["workflow_run_id"], access.actor_id),
        )
        workflow = cur.fetchone()
        if (
            workflow is None
            or workflow["status"] not in {"completed", "withheld", "cancelled", "failed"}
            or str(workflow["agent_run_id"]) != context.identity.run_id
        ):
            raise WorkflowConflict("저장된 업무를 먼저 실행한 뒤 확인한 결과를 알려 주세요.")

    def publish_answer(self, context: RunContext, text: str, tool_call_id: str) -> str:
        access = self._wakeups.resolve_access(context)
        with self._processing._session(access) as cur:
            return self.publish_answer_in_transaction(cur, context, text, tool_call_id)

    def publish_answer_in_transaction(
        self, cur: Any, context: RunContext, text: str, tool_call_id: str
    ) -> str:
        if not isinstance(tool_call_id, str) or not 0 < len(tool_call_id) <= 200:
            raise InvalidValue("manager answer requires its bounded tool call identity")
        text = normalize_summary_body(mask_identity_in_model_text(text))
        digest = sha256(text.encode()).hexdigest()
        access = self._wakeups.resolve_access(context)
        message_id = str(context.identity.authority_context["manager_message_id"])
        self._wakeups.validate_in_transaction(cur, access, context, lock=True)
        item, receipt = self._processing._locked_processing(cur, message_id, access, db_now(cur))
        row = self._run(cur, context.identity.run_id, access.tenant_id, lock=True)
        self._require_lease(cur, row, context)
        self._require_workflow_result(cur, access, context, message_id)
        published = self._published(cur, access.tenant_id, message_id)
        if published is not None:
            if str(published["run_id"]) != context.identity.run_id:
                raise ManagerContractConflict("answer belongs to another manager run")
            if published["tool_call_id"] == tool_call_id and published["content_sha256"] != digest:
                raise ManagerContractConflict("same manager answer call changed its body")
            return str(published["result_message_id"])
        if receipt.status is MessageProcessingStatus.COMPLETED:
            raise PermissionDenied("manager source completed outside its publication ledger")
        if receipt.status is MessageProcessingStatus.FAILED:
            raise PermissionDenied("failed manager source cannot publish an answer")
        receipt = self._settlement_claim(
            cur, receipt, owner=f"manager-run:{context.identity.run_id}"
        )
        result_id = str(
            uuid5(
                NAMESPACE_URL,
                f"manager-answer:{access.tenant_id}:{context.identity.run_id}:{tool_call_id}",
            )
        )
        now = db_now(cur)
        content = self._processing._prepare(
            cur,
            replace(
                item,
                expires_at=min(
                    item.expires_at,
                    datetime.fromisoformat(
                        str(context.identity.authority_context["manager_input_expires_at"])
                    ),
                ),
            ),
            text,
            now,
        )
        result = ConversationMessage(
            access.tenant_id,
            item.conversation_id,
            result_id,
            result_id,
            item.last_sequence + 1,
            "assistant",
            content,
            now,
        )
        assert receipt.lease_owner is not None
        self._processing.complete_in_transaction(
            cur,
            message_id,
            access,
            result,
            owner=receipt.lease_owner,
            expected_generation=receipt.claim_generation,
            now=now,
        )
        self._wakeups.validate_in_transaction(cur, access, context)
        self._require_lease(cur, self._run(cur, context.identity.run_id, access.tenant_id), context)
        cur.execute(
            "INSERT INTO agent_manager_message_publications(tenant_id,source_message_id,"
            "conversation_id,acting_for_actor_id,run_id,tool_call_id,content_sha256,"
            "result_message_id,kind,producer_run_version,producer_lease_owner,created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'answer',%s,%s,%s)",
            (
                access.tenant_id,
                message_id,
                item.conversation_id,
                access.actor_id,
                context.identity.run_id,
                tool_call_id,
                digest,
                result_id,
                context.run_version,
                context.lease_owner,
                db_now(cur),
            ),
        )
        self._audit(
            cur, access, message_id, result_id, context.identity.run_id, "manager_agent_answer"
        )
        return result_id

    @staticmethod
    def _audit(
        cur: Any,
        access: ConversationAccess,
        message_id: str,
        result_id: str,
        run_id: str | None,
        action: str,
    ) -> None:
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,diff_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (
                str(
                    uuid5(
                        NAMESPACE_URL, f"manager-publication-audit:{access.tenant_id}:{result_id}"
                    )
                ),
                access.tenant_id,
                access.actor_id,
                action,
                message_id,
                json.dumps({"result_message_id": result_id, "run_id": run_id}, sort_keys=True),
            ),
        )

    def request_store_selection(
        self, message_id: str, access: ConversationAccess, *, owner: str, generation: int
    ) -> str:
        with self._processing._session(access) as cur:
            item, receipt = self._processing._locked_processing(
                cur, message_id, access, db_now(cur)
            )
            cur.execute(
                "SELECT selected_store_id,created_at FROM agent_conversation_messages "
                "WHERE tenant_id=%s "
                "AND message_id=%s",
                (access.tenant_id, message_id),
            )
            source = cur.fetchone()
            if (
                len(item.store_ids) <= 1
                or source["selected_store_id"] is not None
                or source["created_at"] + self._wakeups._inputs._input_ttl <= db_now(cur)
            ):
                raise PermissionDenied("store question requires an unselected multi-store source")
            published = self._published(cur, access.tenant_id, message_id)
            if published is not None:
                if published["kind"] != "store_selection":
                    raise ManagerContractConflict("source already has an agent answer")
                return str(published["result_message_id"])
            snapshot = self._wakeups._inputs.load_claimed_in_transaction(
                cur,
                message_id,
                access,
                processor_owner=owner,
                generation=generation,
                now=datetime.now(UTC),
            )
            result_id = str(
                uuid5(NAMESPACE_URL, f"manager-store-question:{access.tenant_id}:{message_id}")
            )
            now = db_now(cur)
            content = self._processing._prepare(
                cur, replace(item, expires_at=snapshot.expires_at), _STORE_QUESTION, now
            )
            result = ConversationMessage(
                access.tenant_id,
                item.conversation_id,
                result_id,
                result_id,
                item.last_sequence + 1,
                "assistant",
                content,
                now,
            )
            self._processing.complete_in_transaction(
                cur,
                message_id,
                access,
                result,
                owner=owner,
                expected_generation=generation,
                now=now,
            )
            cur.execute(
                "INSERT INTO agent_manager_message_publications(tenant_id,source_message_id,"
                "conversation_id,acting_for_actor_id,tool_call_id,content_sha256,result_message_id,"
                "kind,created_at) VALUES "
                "(%s,%s,%s,%s,'store-selection',%s,%s,'store_selection',%s)",
                (
                    access.tenant_id,
                    message_id,
                    item.conversation_id,
                    access.actor_id,
                    content.content_sha256,
                    result_id,
                    db_now(cur),
                ),
            )
            self._audit(
                cur, access, message_id, result_id, None, "manager_store_selection_question"
            )
            return result_id

    def _fail_in_transaction(
        self, cur: Any, access: ConversationAccess, context: RunContext
    ) -> None:
        message_id = str(context.identity.authority_context["manager_message_id"])
        _, receipt = self._processing._locked_processing(cur, message_id, access, db_now(cur))
        if receipt.status in {MessageProcessingStatus.COMPLETED, MessageProcessingStatus.FAILED}:
            return
        receipt = self._settlement_claim(
            cur, receipt, owner=f"manager-run:{context.identity.run_id}"
        )
        assert receipt.lease_owner is not None
        failed = fail_message_processing(
            receipt,
            owner=receipt.lease_owner,
            generation=receipt.claim_generation,
            now=db_now(cur),
            error_code="agent_failed",
            max_attempts=receipt.attempts + 1,
        )
        self._processing._persist_processing(cur, failed)

    def finish_failed(self, context: RunContext) -> None:
        access = self._wakeups.resolve_access(context)
        with self._processing._session(access) as cur:
            self._wakeups.validate_in_transaction(cur, access, context, lock=True)
            self._require_lease(
                cur, self._run(cur, context.identity.run_id, access.tenant_id, lock=True), context
            )
            self._fail_in_transaction(cur, access, context)

    def finish_terminal(self, run_id: str, access: ConversationAccess) -> None:
        with self._processing._session(access) as cur:
            context = self._context(self._run(cur, run_id, access.tenant_id))
            self._wakeups.validate_in_transaction(cur, access, context, lock=True)
            row = self._run(cur, run_id, access.tenant_id, lock=True)
            if row["status"] not in TERMINAL_STATES:
                raise PermissionDenied("unfinished manager run cannot retire its source")
            self._fail_in_transaction(cur, access, context)
