"""A selected private Task's preference changes only through its live owner message."""

from __future__ import annotations

import json
from hashlib import sha256
from typing import TYPE_CHECKING, Any

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_interaction import MessageTaskInteractionResult
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.operating_instruction import QuoteNotInSource
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
from src.infrastructure.persistence.manager_interaction import (
    PostgresManagerInteraction,
    _put,
)


class PostgresManagerMessageTaskCommands:
    def __init__(self, wakeups: PostgresManagerAgentWakeups) -> None:
        self._wakeups, self._processing = wakeups, wakeups._inputs._processing
        self._settings = PostgresManagerInteraction(self._processing._connect)

    def _source(
        self, cur: Any, context: RunContext, access: ConversationAccess, *, lock: bool
    ) -> tuple[str, Any]:
        body = self._wakeups.validate_in_transaction(cur, access, context, lock=lock)
        run = PostgresManagerAgentMessages._run(
            cur, context.identity.run_id, access.tenant_id, lock=lock
        )
        PostgresManagerAgentMessages._require_lease(cur, run, context)
        if context.policy.delegation_policy_ref != "manager-internal-v1":
            raise PermissionDenied("Task instruction requires the actual manager message policy")
        source = cur.execute(
            "SELECT message_id,target_case_id,target_case_version,target_interaction_version "
            "FROM agent_conversation_messages WHERE tenant_id=%s AND message_id=%s "
            "AND role='user' AND selected_store_id=%s AND target_case_id IS NOT NULL",
            (
                access.tenant_id,
                context.identity.authority_context["manager_message_id"],
                context.identity.store_id,
            ),
        ).fetchone()
        return body, source

    def context(self, context: RunContext) -> str:
        access = self._wakeups.resolve_access(context)
        with self._processing._session(access) as cur:
            _, source = self._source(cur, context, access, lock=False)
            if source is None:
                return ""
            case_id, store = str(source["target_case_id"]), context.identity.store_id
            assert store is not None
            try:
                self._settings._scope(cur, access, store, case_id)
            except PermissionDenied:
                return json.dumps({"status": "selected_task_unavailable"})
            case = cur.execute(
                "SELECT title,version FROM manager_cases WHERE tenant_id=%s AND case_id=%s",
                (access.tenant_id, case_id),
            ).fetchone()
            current = self._settings._get(cur, access, store, case_id)
            return json.dumps(
                {
                    "case_id": case_id,
                    "title": case["title"],
                    "mode": current.mode if current else None,
                    "case_version": case["version"],
                    "interaction_version": current.version if current else 0,
                    "message_case_version": source["target_case_version"],
                    "message_interaction_version": source["target_interaction_version"],
                },
                ensure_ascii=False,
            )

    def change(
        self, context: RunContext, *, mode: str, source_quote: str, tool_call_id: str
    ) -> MessageTaskInteractionResult:
        if not isinstance(tool_call_id, str) or not tool_call_id.strip() or len(tool_call_id) > 200:
            raise InvalidValue("Task instruction requires its injected call identity")
        if (
            not isinstance(source_quote, str)
            or not source_quote.strip()
            or len(source_quote.encode()) > 2000
        ):
            raise QuoteNotInSource("Task instruction needs the original bounded owner quote")
        quote = source_quote.strip()
        access = self._wakeups.resolve_access(context)
        with self._processing._session(access) as cur:
            body, source = self._source(cur, context, access, lock=True)
            if quote not in body:
                raise QuoteNotInSource("Task instruction is absent from the current owner message")
            if source is None:
                raise InvalidValue("Task instruction requires the owner's selected Task")
            case_id, store = str(source["target_case_id"]), context.identity.store_id
            assert store is not None
            self._settings._scope(cur, access, store, case_id, lock=True)
            key = f"message-task-mode:{source['message_id']}:{case_id}"
            namespace = ["manager_task_interaction_receipts", access.actor_id]
            command = cur.execute(
                "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
                (access.tenant_id, namespace, key),
            ).fetchone()
            quote_hash = sha256(quote.encode()).hexdigest()
            if command is not None:
                if (
                    command["value"].get("source_message_id") != str(source["message_id"])
                    or command["value"].get("source_quote_sha256") != quote_hash
                ):
                    raise ManagerContractConflict("one message cannot change its Task instruction")
            else:
                version = cur.execute(
                    "SELECT version FROM manager_cases WHERE tenant_id=%s AND case_id=%s",
                    (access.tenant_id, case_id),
                ).fetchone()["version"]
                current = self._settings._get(cur, access, store, case_id)
                if (
                    version != source["target_case_version"]
                    or (current.version if current else 0) != source["target_interaction_version"]
                ):
                    raise ManagerContractConflict("Task changed after this message was accepted")
            # A Case lock wait must not extend a message or producer lease.
            self._source(cur, context, access, lock=True)
            saved = self._settings._change_in_transaction(
                cur,
                access,
                store_id=store,
                case_id=case_id,
                mode=mode,
                expected_version=source["target_interaction_version"],
                idempotency_key=key,
            )
            if command is None:
                value = cur.execute(
                    "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
                    (access.tenant_id, namespace, key),
                ).fetchone()["value"]
                _put(
                    cur,
                    access.tenant_id,
                    namespace,
                    key,
                    {
                        **value,
                        "source_message_id": str(source["message_id"]),
                        "source_quote_sha256": quote_hash,
                        "source_run_id": context.identity.run_id,
                        "source_tool_call_id": tool_call_id,
                    },
                )
            current = self._settings._get(cur, access, store, case_id)
            if current is None:
                raise ManagerContractConflict("Task instruction expired before commit")
            self._source(cur, context, access, lock=True)
            return MessageTaskInteractionResult(saved, current, command is not None)


if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_message_task_commands import (
        ManagerMessageTaskCommandsPort,
    )

    def _message_task_command_contract(
        adapter: PostgresManagerMessageTaskCommands,
    ) -> ManagerMessageTaskCommandsPort:
        return adapter
