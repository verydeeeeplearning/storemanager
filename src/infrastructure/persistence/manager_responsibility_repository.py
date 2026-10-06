"""Durable proposed responsibilities and stop barriers, not execution authority.

K04/K05/K10/K11 must wire canonical acceptance, wakeup, control and completion
owners before later states can be persisted. Opaque reference strings cannot
substitute for those owners. Both the adapter and migration fail closed today.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any
from uuid import UUID

from psycopg.errors import SerializationFailure, UniqueViolation
from psycopg.types.json import Jsonb

from src.domain.entities.manager_events import ManagerEvent, ManagerEventType
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerResponsibility,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
    ResponsibilityState,
    _integer,
    _text,
    _uuid,
    transition_manager_responsibility,
)
from src.domain.errors import CrossTenantAccess, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor, ManagerResponsibilityRepositoryPort
from src.infrastructure.persistence.manager_event_repository import PostgresManagerEventRepository
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess


def _timestamp(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    raise TypeError("only aware datetime needs JSON conversion")


def _payload(work: ManagerResponsibility) -> dict[str, Any]:
    return dict(json.loads(json.dumps(asdict(work), default=_timestamp)))


def _hash(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def responsibility_digest(work: ManagerResponsibility) -> str:
    """Hash of the typed metadata snapshot, including scope, policy and stop epoch."""
    return _hash(_payload(work))


def decode_responsibility(payload: dict[str, Any]) -> ManagerResponsibility:
    values = dict(payload)
    values["scope"] = ManagerWorkScope(**values["scope"])
    values["policy"] = ResponsibilityPolicyBinding(**values["policy"])
    values["state"] = ResponsibilityState(values["state"])
    for name in ("starts_at", "ends_at", "created_at", "updated_at"):
        values[name] = datetime.fromisoformat(values[name]) if values[name] is not None else None
    return ManagerResponsibility(**values)


def _policy_id(binding: ResponsibilityPolicyBinding) -> str:
    prefix = "delegation-policy:"
    if not binding.policy_ref.startswith(prefix):
        raise ManagerContractConflict("responsibility needs a canonical delegation policy")
    try:
        result = str(UUID(binding.policy_ref[len(prefix) :]))
    except ValueError as exc:
        raise ManagerContractConflict(
            "responsibility delegation policy identity is invalid"
        ) from exc
    if binding.policy_ref != f"{prefix}{result}":
        raise ManagerContractConflict("responsibility delegation policy reference is noncanonical")
    return result


def _current_policy(cur: Any, work: ManagerResponsibility) -> None:
    """Use the same DB guard as raw app INSERT; existing policy stream owns the lock."""
    cur.execute(
        "SELECT app.require_current_manager_policy(%s,%s,%s,%s,%s)",
        (
            work.scope.tenant_id,
            work.scope.store_id,
            _policy_id(work.policy),
            work.policy.version,
            work.policy.content_hash,
        ),
    )


class PostgresManagerResponsibilityRepository(ManagerResponsibilityRepositoryPort):
    def __init__(
        self,
        access: PostgresManagerRepositoryAccess,
        events: PostgresManagerEventRepository,
        *,
        retention_policy_ref: str,
        retention_seconds: int,
    ) -> None:
        _text(retention_policy_ref, "responsibility retention policy")
        if type(retention_seconds) is not int or not 0 < retention_seconds <= 31_536_000:
            raise ValueError("responsibility retention must be explicit and bounded")
        self._access, self._events = access, events
        self._retention_policy, self._retention_seconds = retention_policy_ref, retention_seconds

    @staticmethod
    def _load(cur: Any, identity: str, scope: ManagerWorkScope, *, lock: bool = False) -> Any:
        cur.execute(
            "SELECT * FROM agent_responsibilities WHERE tenant_id=%s AND responsibility_id=%s "
            "AND store_id IS NOT DISTINCT FROM %s" + (" FOR UPDATE" if lock else ""),
            (scope.tenant_id, identity, scope.store_id),
        )
        return cur.fetchone()

    def get(
        self,
        responsibility_id: str,
        *,
        scope: ManagerWorkScope,
        actor: ManagerRepositoryActor,
    ) -> ManagerResponsibility | None:
        _uuid(responsibility_id, "responsibility_id")
        with self._access.session(scope, actor) as cur:
            row = self._load(cur, responsibility_id, scope)
            return decode_responsibility(row["payload"]) if row is not None else None

    @staticmethod
    def _validate_event(
        work: ManagerResponsibility, actor: ManagerRepositoryActor, event: ManagerEvent
    ) -> None:
        if event.scope != work.scope:
            raise CrossTenantAccess("responsibility event scope differs")
        required_kind = (
            ManagerEventType.RESPONSIBILITY_STOP_REQUESTED
            if work.state is ResponsibilityState.STOP_REQUESTED
            else ManagerEventType.RESPONSIBILITY_REVISED
        )
        if event.actor_ref != actor.principal_id or event.actor_kind != (
            "product_user" if actor.principal_kind == "human" else "platform_service"
        ):
            raise PermissionDenied("responsibility command audit must identify its actual caller")
        if (
            event.aggregate_ref != f"responsibility:{work.responsibility_id}"
            or event.aggregate_version != work.version
            or event.event_type is not required_kind
            or event.policy_ref != work.policy.policy_ref
            or event.payload_ref != f"responsibility:{work.responsibility_id}:v{work.version}"
            or event.occurred_at != work.updated_at
            or event.payload_hash != responsibility_digest(work)
        ):
            raise ManagerContractConflict("responsibility command audit binding differs")

    @staticmethod
    def _supported(work: ManagerResponsibility) -> None:
        if work.state not in {
            ResponsibilityState.PROPOSED,
            ResponsibilityState.STOP_REQUESTED,
        } or any(
            value is not None
            for value in (
                work.acceptance_ref,
                work.wakeup_ref,
                work.control_ref,
                work.completion_ref,
            )
        ):
            raise PermissionDenied(
                "canonical acceptance/wakeup/control/completion owners are not wired"
            )

    def create(
        self,
        responsibility: ManagerResponsibility,
        *,
        actor: ManagerRepositoryActor,
        event: ManagerEvent,
        idempotency_key: str,
    ) -> ManagerResponsibility:
        if (
            responsibility.state is not ResponsibilityState.PROPOSED
            or responsibility.version != 1
            or responsibility.stop_epoch != 0
        ):
            raise PermissionDenied("new responsibility must be a version-one proposed work")
        return self._write(responsibility, actor, event, idempotency_key, None, None)

    def compare_and_set(
        self,
        responsibility: ManagerResponsibility,
        *,
        actor: ManagerRepositoryActor,
        expected_version: int,
        expected_stop_epoch: int,
        event: ManagerEvent,
        idempotency_key: str,
    ) -> ManagerResponsibility:
        _integer(expected_version, "expected_version")
        _integer(expected_stop_epoch, "expected_stop_epoch", 0)
        if responsibility.version != expected_version + 1:
            raise ManagerContractConflict("responsibility candidate version differs")
        return self._write(
            responsibility, actor, event, idempotency_key, expected_version, expected_stop_epoch
        )

    def _write(
        self,
        work: ManagerResponsibility,
        actor: ManagerRepositoryActor,
        event: ManagerEvent,
        key: str,
        version: int | None,
        epoch: int | None,
    ) -> ManagerResponsibility:
        _text(key, "idempotency_key")
        self._supported(work)
        self._validate_event(work, actor, event)
        operation = "create" if version is None else "transition"
        audit = json.loads(json.dumps(asdict(event), default=_timestamp))
        for field in ("event_id", "observed_at"):
            audit.pop(field)
        request_hash = _hash(
            {
                "work": _payload(work),
                "expected_version": version,
                "expected_stop_epoch": epoch,
                "event": audit,
            }
        )
        try:
            with self._access.session(work.scope, actor) as cur:
                lock = json.dumps(
                    (work.scope.tenant_id, actor.principal_kind, actor.principal_id, operation, key)
                )
                cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (lock,))
                cur.execute(
                    "SELECT * FROM agent_responsibility_commands WHERE tenant_id=%s "
                    "AND principal_kind=%s AND principal_id=%s "
                    "AND operation=%s AND idempotency_key=%s",
                    (
                        work.scope.tenant_id,
                        actor.principal_kind,
                        actor.principal_id,
                        operation,
                        key,
                    ),
                )
                replay = cur.fetchone()
                if replay is not None:
                    current = self._load(cur, str(replay["responsibility_id"]), work.scope)
                    if replay["request_hash"] != request_hash or current is None:
                        raise ManagerContractConflict(
                            "responsibility command key or retention differs"
                        )
                    return decode_responsibility(replay["snapshot"])
                current = self._load(cur, work.responsibility_id, work.scope, lock=True)
                cur.execute("SELECT statement_timestamp() AS now")
                if work.updated_at > cur.fetchone()["now"]:
                    raise ManagerContractConflict("responsibility timestamp is in the future")
                if version is None:
                    if current is not None:
                        raise ManagerContractConflict("responsibility identity already exists")
                    _current_policy(cur, work)
                else:
                    if current is None or epoch is None:
                        raise ManagerContractConflict("responsibility is absent or expired")
                    expected = transition_manager_responsibility(
                        responsibility=decode_responsibility(current["payload"]),
                        scope=work.scope,
                        expected_version=version,
                        expected_stop_epoch=epoch,
                        target=work.state,
                        at=work.updated_at,
                    )
                    if expected != work:
                        raise ManagerContractConflict(
                            "responsibility transition rebound immutable metadata"
                        )
                recorded = self._events.append_in_transaction(cur, event)
                cur.execute(
                    "SELECT expires_at FROM agent_manager_events "
                    "WHERE tenant_id=%s AND event_id=%s",
                    (work.scope.tenant_id, recorded.event_id),
                )
                event_row = cur.fetchone()
                if event_row is None:
                    raise ManagerContractConflict("responsibility audit is unavailable")
                if version is None:
                    cur.execute(
                        "INSERT INTO agent_responsibilities(tenant_id,store_id,responsibility_id,"
                        "state,version,stop_epoch,policy_id,policy_version,policy_hash,payload,"
                        "created_at,updated_at,retention_policy_ref,expires_at) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                        "LEAST(%s,statement_timestamp()+%s*interval '1 second')) RETURNING *",
                        (
                            work.scope.tenant_id,
                            work.scope.store_id,
                            work.responsibility_id,
                            work.state.value,
                            work.version,
                            work.stop_epoch,
                            _policy_id(work.policy),
                            work.policy.version,
                            work.policy.content_hash,
                            Jsonb(_payload(work)),
                            work.created_at,
                            work.updated_at,
                            self._retention_policy,
                            event_row["expires_at"],
                            self._retention_seconds,
                        ),
                    )
                else:
                    cur.execute(
                        "UPDATE agent_responsibilities SET state=%s,version=%s,stop_epoch=%s,"
                        "payload=%s,updated_at=%s WHERE tenant_id=%s AND responsibility_id=%s "
                        "AND version=%s AND stop_epoch=%s RETURNING *",
                        (
                            work.state.value,
                            work.version,
                            work.stop_epoch,
                            Jsonb(_payload(work)),
                            work.updated_at,
                            work.scope.tenant_id,
                            work.responsibility_id,
                            version,
                            epoch,
                        ),
                    )
                saved = cur.fetchone()
                if saved is None:
                    raise ManagerContractConflict("responsibility write lost its version fence")
                cur.execute(
                    "INSERT INTO agent_responsibility_commands(tenant_id,store_id,principal_kind,"
                    "principal_id,operation,idempotency_key,request_hash,responsibility_id,"
                    "result_version,event_id,snapshot,expires_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        work.scope.tenant_id,
                        work.scope.store_id,
                        actor.principal_kind,
                        actor.principal_id,
                        operation,
                        key,
                        request_hash,
                        work.responsibility_id,
                        work.version,
                        recorded.event_id,
                        Jsonb(saved["payload"]),
                        saved["expires_at"],
                    ),
                )
                return decode_responsibility(saved["payload"])
        except (UniqueViolation, SerializationFailure) as exc:
            raise ManagerContractConflict("responsibility command or identity conflicts") from exc
