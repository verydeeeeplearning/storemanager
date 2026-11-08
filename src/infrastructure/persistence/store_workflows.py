"""App-role/RLS workflow persistence with atomic CAS and command receipts."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from psycopg.types.json import Jsonb

from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.store_workflow import (
    WorkflowConflict,
    WorkflowDefinition,
    WorkflowNotFound,
    WorkflowUnavailable,
    validate_layout,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity
from src.domain.services.store_workflow_schedule import next_schedule_at
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess

if TYPE_CHECKING:
    from src.domain.interfaces.ports import StoreWorkflowRepositoryPort

    def _workflow_repository_contract(
        adapter: PostgresStoreWorkflowRepository,
    ) -> StoreWorkflowRepositoryPort:
        return adapter


_HEAD = """
 SELECT w.*,r.definition,r.semantic_digest,ar.definition AS schedule_definition
 FROM store_workflows w
 JOIN store_workflow_revisions r USING(tenant_id,store_id,workflow_id)
 LEFT JOIN store_workflow_revisions ar ON ar.tenant_id=w.tenant_id AND ar.store_id=w.store_id
 AND ar.workflow_id=w.workflow_id AND ar.revision=w.active_revision
 WHERE w.tenant_id=%s AND w.store_id=%s AND w.workflow_id=%s
 AND r.revision=w.draft_revision
"""


def _dto(row: dict[str, Any]) -> dict[str, Any]:
    definition = WorkflowDefinition.from_dict(row["definition"])
    trigger = (row.get("schedule_definition") or row["definition"])["trigger"]
    return {
        "workflow_id": str(row["workflow_id"]),
        "store_id": str(row["store_id"]),
        "draft_revision": row["draft_revision"],
        "active_revision": row["active_revision"],
        "layout_revision": row["layout_revision"],
        "state": row["state"],
        "control_version": row["control_version"],
        "cancellation_epoch": row["cancellation_epoch"],
        "schedule": {
            "next_due_at": row["next_due_at"].isoformat() if row["next_due_at"] else None,
            "timezone": trigger.get("timezone"),
            "activation_command_id": str(row["current_activation_command_id"])
            if row["current_activation_command_id"]
            else None,
            "last_error": row["last_schedule_error"],
            "last_checked_at": row["last_schedule_checked_at"].isoformat()
            if row["last_schedule_checked_at"]
            else None,
        },
        "title": definition.payload["title"],
        "definition": definition.to_dict(),
        "layout": row["layout"],
        "semantic_digest": row["semantic_digest"],
        "validation": definition.validation(),
        "updated_at": row["updated_at"].isoformat(),
    }


class PostgresStoreWorkflowRepository:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        assert_current: Callable[[Any], None] | None = None,
    ) -> None:
        self._access = PostgresManagerRepositoryAccess(conn_factory)
        self._assert_current = assert_current

    @contextmanager
    def _session(self, identity: AuthoringIdentity, store_id: str) -> Iterator[Any]:
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        with self._access.session(scope, actor) as cur:
            if self._assert_current is not None:
                self._assert_current(cur)
            yield cur
            if self._assert_current is not None:
                self._assert_current(cur)

    @staticmethod
    def _head(
        cur: Any,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        lock: bool = False,
    ) -> dict[str, Any]:
        key = (identity.tenant_id, store_id, workflow_id)
        if lock:
            # Lock before joining: a concurrent revision update can invalidate a joined snapshot.
            cur.execute(
                "SELECT workflow_id FROM store_workflows "
                "WHERE tenant_id=%s AND store_id=%s AND workflow_id=%s FOR UPDATE",
                key,
            )
            if cur.fetchone() is None:
                raise WorkflowNotFound("현재 매장에서 업무 방식을 찾을 수 없습니다.")
        cur.execute(_HEAD, key)
        row = cur.fetchone()
        if row is None:
            raise WorkflowNotFound("현재 매장에서 업무 방식을 찾을 수 없습니다.")
        return row

    def page(self, identity: AuthoringIdentity, store_id: str) -> list[dict[str, Any]]:
        with self._session(identity, store_id) as cur:
            cur.execute(
                """SELECT w.*,r.definition,r.semantic_digest,ar.definition AS schedule_definition
                FROM store_workflows w
                JOIN store_workflow_revisions r USING(tenant_id,store_id,workflow_id)
                LEFT JOIN store_workflow_revisions ar ON ar.tenant_id=w.tenant_id
                AND ar.store_id=w.store_id AND ar.workflow_id=w.workflow_id
                AND ar.revision=w.active_revision
                WHERE w.tenant_id=%s AND w.store_id=%s AND r.revision=w.draft_revision
                ORDER BY w.updated_at DESC,w.workflow_id LIMIT 100""",
                (identity.tenant_id, store_id),
            )
            return [_dto(row) for row in cur.fetchall()]

    def get(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str, *, active: bool = False
    ) -> dict[str, Any]:
        with self._session(identity, store_id) as cur:
            row = self._head(cur, identity, store_id, workflow_id)
            if active:
                if row["active_revision"] is None:
                    raise WorkflowConflict("아직 적용한 업무 버전이 없습니다.")
                cur.execute(
                    "SELECT definition,semantic_digest FROM store_workflow_revisions WHERE "
                    "tenant_id=%s AND store_id=%s AND workflow_id=%s AND revision=%s",
                    (identity.tenant_id, store_id, workflow_id, row["active_revision"]),
                )
                row.update(cur.fetchone())
            return _dto(row)

    def revisions(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> list[dict[str, Any]]:
        with self._session(identity, store_id) as cur:
            self._head(cur, identity, store_id, workflow_id)
            cur.execute(
                "SELECT revision,definition,semantic_digest,created_at FROM "
                "store_workflow_revisions WHERE tenant_id=%s AND store_id=%s AND "
                "workflow_id=%s ORDER BY revision DESC LIMIT 100",
                (identity.tenant_id, store_id, workflow_id),
            )
            return [{**row, "created_at": row["created_at"].isoformat()} for row in cur.fetchall()]

    def revision(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str, revision: int
    ) -> dict[str, Any]:
        with self._session(identity, store_id) as cur:
            self._head(cur, identity, store_id, workflow_id)
            cur.execute(
                "SELECT revision,definition,semantic_digest,created_at "
                "FROM store_workflow_revisions WHERE tenant_id=%s AND store_id=%s "
                "AND workflow_id=%s AND revision=%s",
                (identity.tenant_id, store_id, workflow_id, revision),
            )
            row = cur.fetchone()
            if row is None:
                raise WorkflowConflict("요청한 업무 버전을 찾을 수 없습니다.")
            return {**row, "created_at": row["created_at"].isoformat()}

    @staticmethod
    def _insert_revision(
        cur: Any,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        revision: int,
        definition: WorkflowDefinition,
    ) -> None:
        cur.execute(
            "INSERT INTO "
            "store_workflow_revisions(tenant_id,store_id,workflow_id,revision,"
            "definition,semantic_digest,created_by) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s)",
            (
                identity.tenant_id,
                store_id,
                workflow_id,
                revision,
                Jsonb(definition.to_dict()),
                definition.semantic_digest,
                identity.actor_id,
            ),
        )

    def command(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str | None,
        *,
        command_id: str,
        operation: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        request = {
            "operation": operation,
            "workflow_id": workflow_id,
            "actor_id": identity.actor_id,
            "payload": {
                key: value for key, value in payload.items() if key != "scheduling_configured"
            },
        }
        try:
            encoded = json.dumps(
                request, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            )
        except (ValueError, TypeError) as exc:
            raise InvalidValue("저장할 업무 입력이 올바르지 않습니다.") from exc
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        with self._session(identity, store_id) as cur:
            # Lock absent command IDs too, so parallel create retries cannot make two heads.
            lock_key = f"workflow:{identity.tenant_id}:{store_id}:{command_id}"
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (lock_key,))
            cur.execute(
                "SELECT request_digest,receipt FROM store_workflow_commands WHERE tenant_id=%s "
                "AND store_id=%s AND command_id=%s",
                (identity.tenant_id, store_id, command_id),
            )
            prior = cur.fetchone()
            if prior is not None:
                if prior["request_digest"] != digest:
                    raise WorkflowConflict("같은 명령 식별자로 다른 내용을 저장할 수 없습니다.")
                return prior["receipt"]
            if operation == "create":
                workflow_id = str(uuid4())
                definition = WorkflowDefinition.from_dict(payload["definition"])
                layout = validate_layout(payload["layout"], definition)
                cur.execute(
                    "INSERT INTO "
                    "store_workflows(tenant_id,store_id,workflow_id,"
                    "draft_revision,layout,created_by) "
                    "VALUES(%s,%s,%s,1,%s,%s)",
                    (identity.tenant_id, store_id, workflow_id, Jsonb(layout), identity.actor_id),
                )
                self._insert_revision(cur, identity, store_id, workflow_id, 1, definition)
            else:
                if workflow_id is None:
                    raise InvalidValue("수정할 업무 방식을 지정해 주세요.")
                row = self._head(cur, identity, store_id, workflow_id, lock=True)
                self._mutate(
                    cur, identity, store_id, workflow_id, command_id, operation, payload, row
                )
            receipt = _dto(self._head(cur, identity, store_id, workflow_id))
            cur.execute(
                "INSERT INTO "
                "store_workflow_commands(tenant_id,store_id,workflow_id,command_id,actor_id,"
                "operation,request_digest,receipt) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    identity.tenant_id,
                    store_id,
                    workflow_id,
                    command_id,
                    identity.actor_id,
                    operation,
                    digest,
                    Jsonb(receipt),
                ),
            )
            return receipt

    def _mutate(
        self,
        cur: Any,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        command_id: str,
        operation: str,
        payload: dict[str, Any],
        row: dict[str, Any],
    ) -> None:
        key = (identity.tenant_id, store_id, workflow_id)
        if operation == "draft":
            if row["draft_revision"] != payload["expected_revision"]:
                raise WorkflowConflict("다른 편집으로 업무 버전이 바뀌었습니다.")
            definition = WorkflowDefinition.from_dict(payload["definition"])
            old_types = {node["id"]: node["type"] for node in row["definition"]["nodes"]}
            if any(
                node["id"] in old_types and old_types[node["id"]] != node["type"]
                for node in definition.payload["nodes"]
            ):
                raise InvalidValue("단계 종류를 바꿀 때는 새 식별자로 추가해 주세요.")
            revision = row["draft_revision"] + 1
            self._insert_revision(cur, identity, store_id, workflow_id, revision, definition)
            node_ids = {node["id"] for node in definition.payload["nodes"]}
            layout = {
                "positions": [
                    position
                    for position in row["layout"]["positions"]
                    if position["node_id"] in node_ids
                ]
            }
            changed = layout != row["layout"]
            cur.execute(
                "UPDATE store_workflows SET "
                "draft_revision=%s,layout=%s,layout_revision=layout_revision+%s,"
                "updated_at=clock_timestamp() "
                "WHERE tenant_id=%s AND store_id=%s AND workflow_id=%s",
                (revision, Jsonb(layout), int(changed), *key),
            )
        elif operation == "layout":
            if row["layout_revision"] != payload["expected_revision"]:
                raise WorkflowConflict("단계 배치가 바뀌었습니다. 최신 배치를 확인해 주세요.")
            layout = validate_layout(
                payload["layout"], WorkflowDefinition.from_dict(row["definition"])
            )
            cur.execute(
                "UPDATE store_workflows SET "
                "layout=%s,layout_revision=layout_revision+1,updated_at=clock_timestamp() "
                "WHERE tenant_id=%s AND store_id=%s AND workflow_id=%s",
                (Jsonb(layout), *key),
            )
        elif operation in {"activate", "control"}:
            if (
                row["active_revision"] != payload["expected_active_revision"]
                or type(payload.get("expected_control_version")) is not int
                or row["control_version"] != payload["expected_control_version"]
            ):
                raise WorkflowConflict("적용 중인 업무 버전이 바뀌었습니다.")
            if (
                operation == "control"
                and payload.get("expected_draft_revision") is not None
                and row["draft_revision"] != payload["expected_draft_revision"]
            ):
                raise WorkflowConflict("작성 중인 업무 버전이 바뀌었습니다.")
            revision = row["active_revision"]
            if operation == "activate":
                if row["draft_revision"] != payload["draft_revision"]:
                    raise WorkflowConflict("작성한 업무 버전이 바뀌었습니다.")
                definition = WorkflowDefinition.from_dict(row["definition"])
                if not definition.validation()["valid"]:
                    raise InvalidValue("업무 연결과 결과 확인 단계를 먼저 완성해 주세요.")
                revision, state = row["draft_revision"], "active"
            else:
                action = payload["action"]
                allowed = {"pause": {"active"}, "resume": {"paused"}, "stop": {"active", "paused"}}
                if action not in allowed or row["state"] not in allowed[action] or revision is None:
                    raise WorkflowConflict("현재 업무 상태에서는 요청한 제어를 할 수 없습니다.")
                state = {"pause": "paused", "resume": "active", "stop": "stopped"}[action]
                cur.execute(
                    "SELECT definition FROM store_workflow_revisions WHERE tenant_id=%s AND "
                    "store_id=%s AND workflow_id=%s AND revision=%s",
                    (*key, revision),
                )
                definition = WorkflowDefinition.from_dict(cur.fetchone()["definition"])
            if (
                state == "active"
                and definition.payload["trigger"]["kind"] == "daily"
                and not payload["scheduling_configured"]
            ):
                raise WorkflowUnavailable(
                    "매일 실행 예약이 아직 연결되지 않았습니다. 직접 실행할 수 있습니다."
                )
            cur.execute("SELECT clock_timestamp() AS now")
            now = cur.fetchone()["now"]
            cur.execute(
                "SELECT id FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
                "AND role=%s AND status='active' AND (role IN ('owner','hq_admin') OR store_id=%s) "
                "ORDER BY id LIMIT 1 FOR SHARE",
                (identity.tenant_id, identity.actor_id, identity.role, store_id),
            )
            membership = cur.fetchone()
            if membership is None:
                raise PermissionDenied("현재 업무를 적용할 멤버십이 없습니다.")
            is_active = state == "active"
            next_due = (
                next_schedule_at(definition.payload["trigger"], after=now)
                if (is_active and definition.payload["trigger"]["kind"] == "daily")
                else None
            )
            activation = command_id if is_active else row["current_activation_command_id"]
            cancelled = int(operation == "control" and payload["action"] in {"pause", "stop"})
            cur.execute(
                "UPDATE store_workflows SET "
                "active_revision=%s,state=%s,control_version=control_version+1,"
                "cancellation_epoch=cancellation_epoch+%s,current_activation_command_id=%s,"
                "next_due_at=%s,last_schedule_error=NULL,last_schedule_checked_at=%s,"
                "updated_at=clock_timestamp() WHERE tenant_id=%s "
                "AND store_id=%s AND workflow_id=%s",
                (revision, state, cancelled, activation, next_due, now, *key),
            )
            cur.execute(
                "INSERT INTO "
                "store_workflow_activations(tenant_id,store_id,workflow_id,command_id,"
                "revision,state,actor_id,acting_for_role,membership_ref) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    *key,
                    command_id,
                    revision,
                    state,
                    identity.actor_id,
                    identity.role,
                    membership["id"],
                ),
            )
        else:
            raise InvalidValue("지원하지 않는 업무 변경 명령입니다.")
