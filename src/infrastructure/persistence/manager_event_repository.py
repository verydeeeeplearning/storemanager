"""Append-only normalized source/audit events; no business-effect authority."""

from __future__ import annotations

import json
from typing import Any

from psycopg.errors import UniqueViolation

from src.domain.entities.manager_events import (
    ManagerEvent,
    ManagerEventType,
    validate_manager_event_replay,
)
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    _text,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ManagerEventRepositoryPort, ManagerRepositoryActor
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess

_COLUMNS = (
    "tenant_id",
    "store_id",
    "event_id",
    "source",
    "source_event_id",
    "event_type",
    "schema_version",
    "aggregate_ref",
    "aggregate_version",
    "causation_id",
    "correlation_ref",
    "actor_kind",
    "actor_ref",
    "payload_ref",
    "payload_hash",
    "evidence_refs",
    "occurred_at",
    "observed_at",
    "policy_ref",
)


def lock_manager_correlation(cur: Any, scope: ManagerWorkScope, correlation_ref: str) -> None:
    """Shared by source publication and selection; held until their transaction commits."""
    cur.execute(
        "SELECT app.lock_manager_correlation(%s,%s,%s)",
        (scope.tenant_id, scope.store_id, correlation_ref),
    )


def _decode(row: dict[str, Any]) -> ManagerEvent:
    return ManagerEvent(
        event_id=str(row["event_id"]),
        scope=ManagerWorkScope(
            str(row["tenant_id"]), str(row["store_id"]) if row["store_id"] else None
        ),
        source=row["source"],
        source_event_id=row["source_event_id"],
        event_type=ManagerEventType(row["event_type"]),
        schema_version=row["schema_version"],
        aggregate_ref=row["aggregate_ref"],
        aggregate_version=row["aggregate_version"],
        causation_id=row["causation_id"],
        correlation_ref=row["correlation_ref"],
        actor_kind=row["actor_kind"],
        actor_ref=row["actor_ref"],
        payload_ref=row["payload_ref"],
        payload_hash=row["payload_hash"],
        evidence_refs=tuple(row["evidence_refs"]),
        occurred_at=row["occurred_at"],
        observed_at=row["observed_at"],
        policy_ref=row["policy_ref"],
    )


class PostgresManagerEventRepository(ManagerEventRepositoryPort):
    def __init__(
        self,
        access: PostgresManagerRepositoryAccess,
        *,
        retention_policy_ref: str,
        retention_seconds: int,
    ) -> None:
        _text(retention_policy_ref, "event retention policy")
        if type(retention_seconds) is not int or not 0 < retention_seconds <= 31_536_000:
            raise InvalidValue("event retention duration must be explicit and bounded")
        self._access = access
        self._retention_policy = retention_policy_ref
        self._retention_seconds = retention_seconds

    @staticmethod
    def _find(
        cur: Any, source: str, source_id: str, scope: ManagerWorkScope
    ) -> ManagerEvent | None:
        cur.execute(
            "SELECT * FROM agent_manager_events "
            "WHERE tenant_id=%s AND source=%s AND source_event_id=%s",
            (scope.tenant_id, source, source_id),
        )
        row = cur.fetchone()
        return _decode(row) if row is not None else None

    def append(self, event: ManagerEvent, *, actor: ManagerRepositoryActor) -> ManagerEvent:
        try:
            with self._access.session(event.scope, actor) as cur:
                return self.append_in_transaction(cur, event)
        except UniqueViolation as exc:
            raise ManagerContractConflict("manager event identity/source conflicts") from exc

    def append_in_transaction(self, cur: Any, event: ManagerEvent) -> ManagerEvent:
        """Only for a caller already inside this access boundary; no independent commit."""
        lock_manager_correlation(cur, event.scope, event.correlation_ref)
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (json.dumps(event.source_key),)
        )
        existing = self._find(cur, event.source, event.source_event_id, event.scope)
        if existing is not None:
            validate_manager_event_replay(existing, event)
            return existing
        values = {
            name: getattr(event, name) for name in _COLUMNS if name not in {"tenant_id", "store_id"}
        }
        values.update(
            tenant_id=event.scope.tenant_id,
            store_id=event.scope.store_id,
            event_type=event.event_type.value,
            evidence_refs=list(event.evidence_refs),
        )
        cur.execute(
            f"INSERT INTO agent_manager_events({','.join(_COLUMNS)},"
            "retention_policy_ref,expires_at) "
            f"VALUES ({','.join('%s' for _ in _COLUMNS)},%s,"
            "statement_timestamp()+%s*interval '1 second') "
            "RETURNING *",
            (*(values[name] for name in _COLUMNS), self._retention_policy, self._retention_seconds),
        )
        return _decode(cur.fetchone())

    def find_source(
        self,
        source: str,
        source_event_id: str,
        *,
        scope: ManagerWorkScope,
        actor: ManagerRepositoryActor,
    ) -> ManagerEvent | None:
        _text(source, "source")
        _text(source_event_id, "source_event_id")
        with self._access.session(scope, actor) as cur:
            existing = self._find(cur, source, source_event_id, scope)
            return existing if existing is not None and existing.scope == scope else None
