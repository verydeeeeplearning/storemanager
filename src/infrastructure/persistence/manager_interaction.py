"""Task-local UX settings in the existing tenant store, with private Case binding."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_interaction import (
    InteractionDefault,
    TaskInteraction,
    validate_interaction_mode,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict, _uuid
from src.domain.errors import AgentRuntimeUnavailable, InvalidValue, PermissionDenied
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.manager_agent_operational_sources import bind_operational_actor
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.manager_task_origins import retained_task_origin
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now

INTERACTION_NAMESPACE = "manager_task_interaction"
MESSAGE_INTERACTION_NAMESPACE = "manager_message_interaction"
DEFAULT_NAMESPACE = "manager_interaction_default"


def interaction_payload(item: TaskInteraction | InteractionDefault) -> dict[str, Any]:
    value = asdict(item)
    for key in ("updated_at", "expires_at"):
        value[key] = value[key].isoformat()
    return value


def interaction_record(value: dict[str, Any]) -> TaskInteraction:
    fields = dict(value)
    for key in ("updated_at", "expires_at"):
        fields[key] = datetime.fromisoformat(fields[key])
    return TaskInteraction(**fields)


def initialize_task_interaction(
    cur: Any,
    *,
    tenant_id: str,
    store_id: str,
    case_id: str,
    actor_id: str,
    source_message_id: str,
    now: datetime,
    expires_at: datetime,
    selected_mode: str | None = None,
) -> None:
    """Called inside acceptance, so a Task cannot lose its selected intake mode."""
    cur.execute(
        "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
        (tenant_id, [MESSAGE_INTERACTION_NAMESPACE, actor_id], source_message_id),
    )
    source = cur.fetchone()
    if source is None and selected_mode is None:
        return  # Legacy intake has no inferred historical user choice.
    value = (
        source["value"]
        if source is not None
        else {"owner_actor_id": actor_id, "expires_at": expires_at.isoformat()}
    )
    if value["owner_actor_id"] != actor_id or datetime.fromisoformat(value["expires_at"]) <= now:
        raise PermissionDenied("message interaction is outside retained owner scope")
    mode = selected_mode or value.get("mode")
    if mode is None:
        if value.get("choice_required"):
            raise InvalidValue("a new Task needs the user's interaction choice")
        return
    item = TaskInteraction(
        tenant_id,
        store_id,
        case_id,
        actor_id,
        validate_interaction_mode(mode),
        "default" if selected_mode is None and value.get("source") == "default" else "task",
        1,
        now,
        expires_at,
    )
    _put(cur, tenant_id, [INTERACTION_NAMESPACE, actor_id], case_id, interaction_payload(item))


def _put(cur: Any, tenant_id: str, namespace: list[str], key: str, value: dict[str, Any]) -> None:
    cur.execute(
        "INSERT INTO agent_store(tenant_id,namespace,key,value) VALUES(%s,%s,%s,%s) "
        "ON CONFLICT(tenant_id,namespace,key) DO UPDATE SET value=EXCLUDED.value,updated_at=now()",
        (tenant_id, namespace, key, Jsonb(value)),
    )


def initialize_child_task_interaction(
    cur: Any,
    access: ConversationAccess,
    *,
    store_id: str,
    parent_case_id: str,
    child_case_id: str,
    expires_at: datetime,
) -> None:
    cur.execute(
        "SELECT case_id FROM manager_cases WHERE tenant_id=%s AND store_id=%s AND case_id=%s "
        "FOR SHARE",
        (access.tenant_id, store_id, parent_case_id),
    )
    if cur.fetchone() is None:
        raise PermissionDenied("interaction parent is no longer available")
    parent = PostgresManagerInteraction._get(cur, access, store_id, parent_case_id)
    if parent is None:
        return
    origin = retained_task_origin(cur, access, store_id=store_id, case_id=child_case_id)
    if origin is None or str(origin["parent_case_id"]) != parent_case_id:
        raise PermissionDenied("child interaction requires its exact private parent")
    child = parent.for_child(
        child_case_id, now=db_now(cur), expires_at=min(expires_at, origin["expires_at"])
    )
    _put(
        cur,
        access.tenant_id,
        [INTERACTION_NAMESPACE, access.actor_id],
        child_case_id,
        interaction_payload(child),
    )


class PostgresManagerInteraction:
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        preference_retention_seconds: int | None = None,
        preference_retention_policy_ref: str | None = None,
    ) -> None:
        self._connect = conn_factory
        self._preference_seconds = preference_retention_seconds
        self._preference_policy = preference_retention_policy_ref

    @staticmethod
    def _default_scope(cur: Any, access: ConversationAccess, store_id: str) -> None:
        _uuid(store_id, "store_id")
        if access.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("interaction preference requires current manager authority")
        require_store_in_scope(cur, access, store_id)

    @staticmethod
    def _get_default(
        cur: Any, access: ConversationAccess, store_id: str, now: datetime
    ) -> InteractionDefault | None:
        cur.execute(
            "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
            (access.tenant_id, [DEFAULT_NAMESPACE, access.actor_id], store_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        value = dict(row["value"])
        for key in ("updated_at", "expires_at"):
            value[key] = datetime.fromisoformat(value[key])
        item = InteractionDefault(**value)
        if (item.tenant_id, item.store_id, item.owner_actor_id) != (
            access.tenant_id,
            store_id,
            access.actor_id,
        ):
            raise PermissionDenied("preference is outside its private scope")
        return item if item.expires_at > now else None

    def get_default(
        self, access: ConversationAccess, *, store_id: str
    ) -> InteractionDefault | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._default_scope(cur, access, store_id)
                return self._get_default(cur, access, store_id, db_now(cur))

    def change_default(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        mode: str,
        expected_version: int,
        idempotency_key: str,
    ) -> InteractionDefault:
        from src.infrastructure.persistence.conversation_repository import _hash, _request

        if (
            not self._preference_policy
            or self._preference_seconds is None
            or not 1 <= self._preference_seconds <= 31_536_000
        ):
            raise AgentRuntimeUnavailable("interaction default retention is not configured")
        digest = _hash({"store_id": store_id, "mode": mode, "expected_version": expected_version})
        _request(idempotency_key, digest)
        validate_interaction_mode(mode)
        if type(expected_version) is not int or expected_version < 0:
            raise InvalidValue("invalid interaction default version")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._default_scope(cur, access, store_id)
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"interaction-default:{access.tenant_id}:{access.actor_id}:{store_id}",),
                )
                namespace = ["manager_interaction_default_receipts", access.actor_id]
                cur.execute(
                    "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
                    (access.tenant_id, namespace, idempotency_key),
                )
                prior, now = cur.fetchone(), db_now(cur)
                if prior is not None:
                    if (
                        prior["value"]["request_hash"] != digest
                        or datetime.fromisoformat(prior["value"]["expires_at"]) <= now
                    ):
                        raise ManagerContractConflict(
                            "interaction default command changed or expired"
                        )
                    value = dict(prior["value"]["response"])
                    for key in ("updated_at", "expires_at"):
                        value[key] = datetime.fromisoformat(value[key])
                    return InteractionDefault(**value)
                current = self._get_default(cur, access, store_id, now)
                if expected_version != (current.version if current else 0):
                    raise ManagerContractConflict("interaction default version changed")
                item = InteractionDefault(
                    access.tenant_id,
                    store_id,
                    access.actor_id,
                    validate_interaction_mode(mode),
                    expected_version + 1,
                    now,
                    now + timedelta(seconds=self._preference_seconds),
                    self._preference_policy,
                )
                payload = interaction_payload(item)
                _put(cur, access.tenant_id, [DEFAULT_NAMESPACE, access.actor_id], store_id, payload)
                _put(
                    cur,
                    access.tenant_id,
                    namespace,
                    idempotency_key,
                    {
                        "request_hash": digest,
                        "response": payload,
                        "owner_actor_id": access.actor_id,
                        "store_id": store_id,
                        "expires_at": item.expires_at.isoformat(),
                    },
                )
                cur.execute(
                    "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref) "
                    "VALUES(%s,%s,%s,'manager.interaction.default',%s,%s,%s)",
                    (
                        str(uuid4()),
                        access.tenant_id,
                        access.actor_id,
                        store_id,
                        now,
                        f"sha256:{digest}",
                    ),
                )
                return item

    def _scope(
        self,
        cur: Any,
        access: ConversationAccess,
        store_id: str,
        case_id: str,
        *,
        lock: bool = False,
    ) -> datetime:
        if access.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("manager interaction requires current manager authority")
        require_store_in_scope(cur, access, store_id)
        bind_operational_actor(
            cur, access, store_id, PostgresManagerRepositoryAccess(self._connect)
        )
        cur.execute(
            "SELECT o.expires_at FROM manager_cases c "
            "JOIN LATERAL app.manager_task_origin(c.tenant_id,c.store_id,c.case_id,%s) o ON true "
            "WHERE c.tenant_id=%s AND c.store_id=%s AND c.case_id=%s "
            + ("FOR UPDATE OF c" if lock else "FOR SHARE OF c"),
            (access.actor_id, access.tenant_id, store_id, case_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("Task is outside the current private retained scope")
        return row["expires_at"]

    @staticmethod
    def _get(
        cur: Any, access: ConversationAccess, store_id: str, case_id: str
    ) -> TaskInteraction | None:
        cur.execute(
            "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
            (access.tenant_id, [INTERACTION_NAMESPACE, access.actor_id], case_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        item = interaction_record(row["value"])
        if (item.tenant_id, item.owner_actor_id, item.store_id, item.case_id) != (
            access.tenant_id,
            access.actor_id,
            store_id,
            case_id,
        ) or item.expires_at <= db_now(cur):
            raise PermissionDenied("interaction differs from retained storage scope")
        return item

    def get(
        self, access: ConversationAccess, *, store_id: str, case_id: str
    ) -> TaskInteraction | None:
        _uuid(store_id, "store_id")
        _uuid(case_id, "case_id")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._scope(cur, access, store_id, case_id)
                return self._get(cur, access, store_id, case_id)

    def for_run(
        self, access: ConversationAccess, *, store_id: str, case_id: str
    ) -> TaskInteraction | None:
        """Called only after the operational run's existing current-binding guard.

        Original private Tasks and their verified children can have a selection.
        Unselected legacy or proactive work never borrows a historical choice.
        """
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, access, store_id)
                bind_operational_actor(
                    cur, access, store_id, PostgresManagerRepositoryAccess(self._connect)
                )
                if retained_task_origin(cur, access, store_id=store_id, case_id=case_id) is None:
                    return None
                self._scope(cur, access, store_id, case_id)
                return self._get(cur, access, store_id, case_id)

    def change(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        case_id: str,
        mode: str,
        expected_version: int,
        idempotency_key: str,
    ) -> TaskInteraction:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self._change_in_transaction(
                    cur,
                    access,
                    store_id=store_id,
                    case_id=case_id,
                    mode=mode,
                    expected_version=expected_version,
                    idempotency_key=idempotency_key,
                )

    def _change_in_transaction(
        self,
        cur: Any,
        access: ConversationAccess,
        *,
        store_id: str,
        case_id: str,
        mode: str,
        expected_version: int,
        idempotency_key: str,
    ) -> TaskInteraction:
        _uuid(store_id, "store_id")
        _uuid(case_id, "case_id")
        validate_interaction_mode(mode)
        if type(expected_version) is not int or expected_version < 0:
            raise InvalidValue("expected interaction version must be nonnegative")
        if not 1 <= len(idempotency_key) <= 200 or any(
            ord(char) < 33 or ord(char) == 127 for char in idempotency_key
        ):
            raise InvalidValue("idempotency key must be bounded printable text")
        digest = sha256(
            json.dumps([store_id, case_id, mode, expected_version]).encode()
        ).hexdigest()
        expiry = self._scope(cur, access, store_id, case_id, lock=True)
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"manager-interaction:{access.tenant_id}:{case_id}",),
        )
        namespace = ["manager_task_interaction_receipts", access.actor_id]
        cur.execute(
            "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
            (access.tenant_id, namespace, idempotency_key),
        )
        replay = cur.fetchone()
        now = db_now(cur)
        if replay is not None:
            if replay["value"]["request_hash"] != digest:
                raise ManagerContractConflict("interaction command content changed")
            item = interaction_record(replay["value"]["response"])
            if item.expires_at <= now:
                raise ManagerContractConflict("interaction command expired")
            return item
        current = self._get(cur, access, store_id, case_id)
        if current is None:
            if expected_version != 0:
                raise ManagerContractConflict("interaction version changed")
            item = TaskInteraction(
                access.tenant_id,
                store_id,
                case_id,
                access.actor_id,
                validate_interaction_mode(mode),
                "task",
                1,
                now,
                expiry,
            )
        else:
            item = current.change(mode, expected_version=expected_version, now=now)
        payload = interaction_payload(item)
        resume_id = uuid5(
            NAMESPACE_URL, f"interaction-resume:{access.tenant_id}:{case_id}:{item.version}"
        )
        resume_ref = f"manager-interaction:{resume_id}"
        _put(
            cur,
            access.tenant_id,
            [INTERACTION_NAMESPACE, access.actor_id],
            case_id,
            payload,
        )
        _put(
            cur,
            access.tenant_id,
            namespace,
            idempotency_key,
            {
                "request_hash": digest,
                "response": payload,
                "before": interaction_payload(current) if current is not None else None,
                "resume_ref": resume_ref,
                "store_id": store_id,
                "owner_actor_id": access.actor_id,
                "expires_at": item.expires_at.isoformat(),
            },
        )
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref) "
            "VALUES(%s,%s,%s,'manager.interaction.change',%s,%s,%s)",
            (
                str(uuid4()),
                access.tenant_id,
                access.actor_id,
                case_id,
                now,
                f"sha256:{digest}",
            ),
        )
        if (
            current is not None
            and current.feedback_artifact_ref is not None
            and item.mode == "autonomous"
        ):
            self._release_optional_wait(cur, access, current, now=now, ref=resume_ref)
        return item

    def _release_optional_wait(
        self,
        cur: Any,
        access: ConversationAccess,
        current: TaskInteraction,
        *,
        now: datetime,
        ref: str,
    ) -> None:
        from datetime import timedelta

        from src.domain.value_objects.manager import CaseLifecycle, NextActionKind
        from src.infrastructure.persistence.manager_agent_case_notes import (
            PostgresManagerAgentCaseNotes,
        )
        from src.infrastructure.persistence.manager_case_repository import (
            PostgresManagerCaseRepository,
        )

        case = PostgresManagerCaseRepository(self._connect).lock_in_transaction(
            cur,
            current.case_id,
            GucTenantScope(access.tenant_id),
            store_id=current.store_id,
        )
        if (
            case.lifecycle is not CaseLifecycle.NEEDS_TAKEOVER
            or case.next_user_action is None
            or case.next_user_action.kind is not NextActionKind.PROVIDE_FEEDBACK
            or case.version != current.feedback_case_version
            or f"manager-agent-case-question:{current.feedback_note_id}" not in case.evidence_refs
        ):
            return
        due = now + timedelta(minutes=1)
        if current.expires_at <= due:
            raise ManagerContractConflict("feedback wait has insufficient retained time to resume")
        PostgresManagerAgentCaseNotes(self._connect)._resume_in_transaction(
            cur,
            case,
            access,
            ref=ref,
            event_id=ref.split(":", 1)[1],
            due=due,
            now=now,
            reason_code="optional_feedback_released",
        )
