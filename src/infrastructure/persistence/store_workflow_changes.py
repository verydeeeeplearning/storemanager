"""App-role/RLS change-set ledger; a draft save and its decision record commit together."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from psycopg.types.json import Jsonb

from src.domain.entities.store_workflow import (
    WorkflowConflict,
    WorkflowDefinition,
    WorkflowNotFound,
)
from src.domain.entities.store_workflow_change import (
    CHANGE_ORIGINS,
    change_outcome,
    next_change_status,
    require_undoable,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import AuthoringIdentity
from src.infrastructure.persistence.store_workflows import PostgresStoreWorkflowRepository

if TYPE_CHECKING:
    from src.domain.interfaces.ports import StoreWorkflowChangesPort

    def _changes_contract(adapter: PostgresStoreWorkflowChanges) -> StoreWorkflowChangesPort:
        return adapter


_CLOSED = {"cancel": "cancelled", "undo": "undone"}


def _digest(value: dict[str, Any]) -> str:
    try:
        encoded = json.dumps(
            value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )
    except (ValueError, TypeError) as exc:
        raise InvalidValue("저장할 수정 연산이 올바르지 않습니다.") from exc
    return hashlib.sha256(encoded.encode()).hexdigest()


def _request_digest(
    identity: AuthoringIdentity,
    workflow_id: str,
    origin: str,
    source_message_id: str | None,
    operations: list[dict[str, Any]],
) -> str:
    # The base revision is not part of the request: a retry after a GUI edit is the same request.
    return _digest(
        {
            "workflow_id": workflow_id,
            "actor_id": identity.actor_id,
            "origin": origin,
            "source_message_id": source_message_id,
            "operations": operations,
        }
    )


def _dto(row: dict[str, Any]) -> dict[str, Any]:
    def text(value: Any) -> str | None:
        return None if value is None else str(value)

    return {
        "change_id": str(row["change_id"]),
        "workflow_id": str(row["workflow_id"]),
        "store_id": str(row["store_id"]),
        "actor_id": str(row["actor_id"]),
        "origin": row["origin"],
        "source_message_id": text(row["source_message_id"]),
        "status": row["status"],
        "operations": row["operations"],
        "summary": row["summary"],
        "base_draft_revision": row["base_draft_revision"],
        "base_active_revision": row["base_active_revision"],
        "base_control_version": row["base_control_version"],
        "base_state": row["base_state"],
        "proposed_definition": row["proposed_definition"],
        "proposed_semantic_digest": row["proposed_semantic_digest"],
        "check": row["check_report"],
        "result_revision": row["result_revision"],
        "undo_revision": row["undo_revision"],
        "failure_code": row["failure_code"],
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
        "closed_at": row["closed_at"].isoformat() if row["closed_at"] else None,
    }


class PostgresStoreWorkflowChanges:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        assert_current: Callable[[Any], None] | None = None,
    ) -> None:
        self._repository = PostgresStoreWorkflowRepository(
            conn_factory, assert_current=assert_current
        )

    def record(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        origin: str,
        source_message_id: str | None,
        base_draft_revision: int,
        operations: list[dict[str, Any]],
        summary: list[str],
        proposed_definition: dict[str, Any],
        check_report: dict[str, Any],
        outcome: str,
    ) -> dict[str, Any]:
        if origin not in CHANGE_ORIGINS or type(base_draft_revision) is not int:
            raise InvalidValue("변경안의 출처와 기준 버전을 확인해 주세요.")
        proposed = WorkflowDefinition.from_dict(proposed_definition)
        # The ledger never stores an outcome that its own check report does not support.
        if (
            outcome != change_outcome(check_report)
            or check_report.get("semantic_digest") != proposed.semantic_digest
        ):
            raise InvalidValue("검사 결과와 변경 내용이 일치하지 않습니다.")
        digest = _request_digest(identity, workflow_id, origin, source_message_id, operations)
        with self._repository._session(identity, store_id) as cur:
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (f"workflow-change:{identity.tenant_id}:{store_id}:{command_id}",),
            )
            prior = self._prior(cur, identity, store_id, command_id, digest)
            if prior is not None:
                return prior
            head = self._repository._head(cur, identity, store_id, workflow_id, lock=True)
            status, result_revision, failure = outcome, None, None
            if head["draft_revision"] != base_draft_revision:
                # A GUI edit landed after the manager read the draft; keep the GUI edit.
                status, failure = "save_failed", "draft_changed"
            elif outcome == "applied":
                self._repository._mutate(
                    cur,
                    identity,
                    store_id,
                    workflow_id,
                    command_id,
                    "draft",
                    {"expected_revision": base_draft_revision, "definition": proposed.to_dict()},
                    head,
                )
                result_revision = base_draft_revision + 1
            cur.execute(
                "INSERT INTO store_workflow_change_sets(tenant_id,store_id,change_id,workflow_id,"
                "command_id,request_digest,actor_id,origin,source_message_id,operations,summary,"
                "base_draft_revision,base_active_revision,base_control_version,base_state,"
                "proposed_definition,proposed_semantic_digest,check_report,status,"
                "result_revision,failure_code) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "RETURNING *",
                (
                    identity.tenant_id,
                    store_id,
                    str(uuid4()),
                    workflow_id,
                    command_id,
                    digest,
                    identity.actor_id,
                    origin,
                    source_message_id,
                    Jsonb(operations),
                    Jsonb(summary),
                    base_draft_revision,
                    head["active_revision"],
                    head["control_version"],
                    head["state"],
                    Jsonb(proposed.to_dict()),
                    proposed.semantic_digest,
                    Jsonb(check_report),
                    status,
                    result_revision,
                    failure,
                ),
            )
            return _dto(cur.fetchone())

    @staticmethod
    def _prior(
        cur: Any, identity: AuthoringIdentity, store_id: str, command_id: str, digest: str
    ) -> dict[str, Any] | None:
        cur.execute(
            "SELECT * FROM store_workflow_change_sets WHERE tenant_id=%s AND store_id=%s "
            "AND command_id=%s",
            (identity.tenant_id, store_id, command_id),
        )
        prior = cur.fetchone()
        if prior is None:
            return None
        if prior["request_digest"] != digest:
            raise WorkflowConflict("같은 변경 명령으로 다른 수정을 요청할 수 없습니다.")
        return _dto(prior)

    def replay(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        origin: str,
        source_message_id: str | None,
        operations: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        """Return the first receipt of a retried command before edits meet the moved draft."""
        digest = _request_digest(identity, workflow_id, origin, source_message_id, operations)
        with self._repository._session(identity, store_id) as cur:
            return self._prior(cur, identity, store_id, command_id, digest)

    def cancel(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        change_id: str,
        *,
        command_id: str,
    ) -> dict[str, Any]:
        return self._close(identity, store_id, workflow_id, change_id, command_id, "cancel")

    def undo(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        change_id: str,
        *,
        command_id: str,
    ) -> dict[str, Any]:
        return self._close(identity, store_id, workflow_id, change_id, command_id, "undo")

    def _close(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        change_id: str,
        command_id: str,
        action: str,
    ) -> dict[str, Any]:
        key = (identity.tenant_id, store_id, workflow_id)
        with self._repository._session(identity, store_id) as cur:
            head = self._repository._head(cur, identity, store_id, workflow_id, lock=True)
            cur.execute(
                "SELECT * FROM store_workflow_change_sets WHERE tenant_id=%s AND store_id=%s "
                "AND workflow_id=%s AND change_id=%s FOR UPDATE",
                (*key, change_id),
            )
            row = cur.fetchone()
            if row is None:
                raise WorkflowNotFound("현재 업무 방식에서 변경안을 찾을 수 없습니다.")
            if row["closed_command_id"] is not None and str(row["closed_command_id"]) == command_id:
                if row["status"] != _CLOSED[action]:
                    raise WorkflowConflict("같은 명령으로 다른 처리를 요청할 수 없습니다.")
                return _dto(row)
            status = next_change_status(row["status"], action)
            undo_revision = None
            if action == "undo":
                require_undoable(
                    result_revision=row["result_revision"],
                    head_draft_revision=head["draft_revision"],
                )
                cur.execute(
                    "SELECT definition FROM store_workflow_revisions WHERE tenant_id=%s AND "
                    "store_id=%s AND workflow_id=%s AND revision=%s",
                    (*key, row["base_draft_revision"]),
                )
                base = cur.fetchone()["definition"]
                self._repository._mutate(
                    cur,
                    identity,
                    store_id,
                    workflow_id,
                    command_id,
                    "draft",
                    {"expected_revision": head["draft_revision"], "definition": base},
                    head,
                )
                undo_revision = head["draft_revision"] + 1
            cur.execute(
                "UPDATE store_workflow_change_sets SET status=%s,undo_revision=%s,"
                "closed_command_id=%s,closed_by=%s,closed_at=clock_timestamp(),"
                "updated_at=clock_timestamp() WHERE tenant_id=%s AND store_id=%s "
                "AND workflow_id=%s AND change_id=%s RETURNING *",
                (status, undo_revision, command_id, identity.actor_id, *key, change_id),
            )
            return _dto(cur.fetchone())

    def list(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> list[dict[str, Any]]:
        with self._repository._session(identity, store_id) as cur:
            self._repository._head(cur, identity, store_id, workflow_id)
            cur.execute(
                "SELECT * FROM store_workflow_change_sets WHERE tenant_id=%s AND store_id=%s "
                "AND workflow_id=%s ORDER BY created_at DESC,change_id LIMIT 100",
                (identity.tenant_id, store_id, workflow_id),
            )
            return [_dto(row) for row in cur.fetchall()]
