"""A user's Run click atomically joins a workflow receipt to the existing message worker."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from hashlib import sha256
from typing import Any
from uuid import uuid4

from src.domain.entities.manager_conversation import (
    ConversationAccess,
    ConversationMessage,
    MessageProcessingReceipt,
    MessageProcessingStatus,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.conversation_repository import (
    PostgresManagerConversationRepository,
)


class PostgresStoreWorkflowQueue:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        retention_policy_ref: str,
        retention_seconds: int,
    ) -> None:
        if (
            not isinstance(retention_policy_ref, str)
            or not retention_policy_ref.strip()
            or type(retention_seconds) is not int
            or not 0 < retention_seconds <= 31_536_000
        ):
            raise InvalidValue("workflow queue requires its explicit bounded retention")
        self._repository = PostgresManagerConversationRepository(conn_factory)
        self._policy, self._seconds = retention_policy_ref, retention_seconds

    def __call__(
        self, cur: Any, identity: AuthoringIdentity, store_id: str, workflow_run_id: str
    ) -> dict[str, Any]:
        require_store_in_scope(cur, identity, store_id)
        run = cur.execute(
            "SELECT workflow_id,revision,trigger_kind,activation_command_id,scheduled_for_at "
            "FROM store_workflow_runs WHERE tenant_id=%s "
            "AND store_id=%s AND run_id=%s AND requested_by=%s AND status='queued' FOR UPDATE",
            (identity.tenant_id, store_id, workflow_run_id, identity.actor_id),
        ).fetchone()
        if run is None:
            raise PermissionDenied("workflow queue requires its user's accepted run")
        access = ConversationAccess(
            identity.tenant_id, identity.actor_id, frozenset({store_id}), identity.role
        )
        now = cur.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        conversation_id, message_id, client_id = (str(uuid4()) for _ in range(3))
        # The outer run-command transaction owns idempotency and rollback for these rows too.
        cur.execute(
            "INSERT INTO agent_conversations(tenant_id,conversation_id,owner_actor_id,"
            "scope_count,version,last_sequence,status,created_at,updated_at,expires_at,"
            "retention_policy_ref) VALUES(%s,%s,%s,1,1,0,'active',%s,%s,%s,%s)",
            (
                identity.tenant_id,
                conversation_id,
                identity.actor_id,
                now,
                now,
                now + timedelta(seconds=self._seconds),
                self._policy,
            ),
        )
        cur.execute(
            "INSERT INTO agent_conversation_stores(tenant_id,conversation_id,store_id) "
            "VALUES(%s,%s,%s)",
            (identity.tenant_id, conversation_id, store_id),
        )
        item = self._repository._load(cur, conversation_id, access, now=now, write=True)
        instruction = "화면에서 선택한 업무 흐름의 저장된 버전을 지금 실행하고 결과를 알려 주세요."
        if run["trigger_kind"] == "schedule":
            instruction = (
                "저장된 운영 위임에 따른 예약 실행입니다. "
                "이번 실행은 새로운 사용자 발언이 아닙니다. "
                f"적용 명령 {run['activation_command_id']}, "
                f"예약 시각 {run['scheduled_for_at'].isoformat()}. "
                "이 예약에 결속된 업무 흐름의 저장된 버전을 실행하고 결과를 알려 주세요."
            )
        content = self._repository._prepare(
            cur,
            item,
            instruction,
            now,
        )
        workflow_id, revision = str(run["workflow_id"]), int(run["revision"])
        message = ConversationMessage(
            identity.tenant_id,
            conversation_id,
            message_id,
            client_id,
            1,
            "user",
            content,
            now,
            selected_store_id=store_id,
            selected_workflow_id=workflow_id,
            expected_workflow_revision=revision,
            workflow_run_id=workflow_run_id,
        )
        binding = self._repository._append_binding(
            conversation_id,
            client_id,
            content.content_sha256,
            self._policy,
            1,
            selected_store_id=store_id,
            selected_workflow_id=workflow_id,
            expected_workflow_revision=revision,
            workflow_run_id=workflow_run_id,
        )
        receipt = self._repository._append(
            cur,
            item,
            message,
            MessageProcessingReceipt(
                identity.tenant_id,
                conversation_id,
                message_id,
                MessageProcessingStatus.PENDING,
                now,
            ),
            access,
            expected_version=1,
            idempotency_key=f"workflow-run:{workflow_run_id}",
            request_hash=sha256(workflow_run_id.encode()).hexdigest(),
            binding=binding,
            now=now,
        )
        return {"conversation_id": conversation_id, "message_id": receipt.message_id}
