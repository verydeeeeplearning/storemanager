"""Postgres/RLS adapter for governed soft preferences."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.errors import InvalidValue
from src.domain.services.soft_memory import (
    MemoryCandidate,
    MemoryContextItem,
    MemoryMutation,
    MemoryNamespace,
    memory_value_quarantine_reasons,
    validate_memory_candidate,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_REF = re.compile(r"^[^\s:]+:[^\s]+$")


class MemoryConflict(RuntimeError):
    """A candidate is stale, invalid for transition, or conflicts with current memory."""


class MemoryIntegrityError(RuntimeError):
    """A stored active row failed the read-side trust boundary."""


def _now(value: datetime | None) -> datetime:
    result = value or datetime.now(UTC)
    if result.tzinfo is None or result.utcoffset() is None:
        raise InvalidValue("memory timestamps must be timezone-aware")
    return result.astimezone(UTC)


def _ref(value: str, name: str) -> str:
    result = value.strip()
    if not _REF.fullmatch(result) or len(result) > 300:
        raise InvalidValue(f"{name} must be a bounded opaque reference")
    return result


def _text(value: str, name: str, *, maximum: int = 500) -> str:
    result = value.strip()
    if not result or len(result) > maximum:
        raise InvalidValue(f"bounded {name} is required")
    return result


def _consent_id(value: str) -> str:
    value = _ref(value, "consent_ref")
    prefix, identifier = value.split(":", 1)
    if prefix != "consent":
        raise InvalidValue("consent_ref must identify a consent record")
    try:
        return str(UUID(identifier))
    except ValueError as exc:
        raise InvalidValue("consent_ref must identify a consent record") from exc


def _approval_id(value: str) -> str:
    value = _ref(value, "approval_ref")
    prefix, identifier = value.split(":", 1)
    if prefix != "approval":
        raise InvalidValue("approval_ref must identify an approval request")
    try:
        return str(UUID(identifier))
    except ValueError as exc:
        raise InvalidValue("approval_ref must identify an approval request") from exc


class PostgresSoftMemoryStore:
    """Propose-only store; only an explicit approval transition makes rows retrievable."""

    def __init__(self, conn_factory: Any) -> None:
        self._connect = conn_factory

    def propose(
        self,
        namespace: MemoryNamespace,
        candidate: MemoryCandidate,
        *,
        now: datetime | None = None,
    ) -> MemoryMutation:
        checked = validate_memory_candidate(namespace, candidate, now=_now(now))
        consent_id = _consent_id(checked.consent_ref)
        proposal_id = str(
            uuid5(
                NAMESPACE_URL,
                "store-os:soft-memory:"
                f"{namespace.tenant_id}:{namespace.user_id}:{namespace.agent_name}:"
                f"{checked.provenance_ref}:{checked.value_digest}",
            )
        )
        with self._connect() as conn, conn.transaction():
            GucTenantScope(namespace.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_live_consent(cur, namespace, consent_id)
                cur.execute(
                    "SELECT id,status,version,conflicts_with FROM agent_soft_memories "
                    "WHERE tenant_id=%s AND user_id=%s AND agent_name=%s AND id=%s",
                    (
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        proposal_id,
                    ),
                )
                replay = cur.fetchone()
                if replay is not None:
                    return MemoryMutation(
                        str(replay["id"]),
                        replay["status"],
                        replay["version"],
                        str(replay["conflicts_with"])
                        if replay["conflicts_with"] is not None
                        else None,
                    )
                cur.execute(
                    "SELECT id,version,value_digest FROM agent_soft_memories "
                    "WHERE tenant_id=%s AND user_id=%s AND agent_name=%s "
                    "AND memory_kind=%s AND memory_key=%s AND status='active' "
                    "AND expires_at>%s AND consent_withdrawn_at IS NULL FOR UPDATE",
                    (
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        checked.kind,
                        checked.key,
                        checked.proposed_at,
                    ),
                )
                active = cur.fetchone()
                if active is not None and active["value_digest"] == checked.value_digest:
                    return MemoryMutation(str(active["id"]), "duplicate", active["version"])
                conflict_id = str(active["id"]) if active is not None else None
                conflict_version = active["version"] if active is not None else None
                cur.execute(
                    "INSERT INTO agent_soft_memories("
                    "id,tenant_id,user_id,agent_name,memory_kind,memory_key,value,value_digest,"
                    "provenance_ref,source_digest,consent_ref,consent_record_id,legal_basis,confidence,status,"
                    "quarantine_reasons,requires_approval,conflicts_with,conflicts_with_version,"
                    "proposed_at,expires_at,version) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,%s,%s,%s,%s,1) "
                    "ON CONFLICT (id) DO NOTHING RETURNING id",
                    (
                        proposal_id,
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        checked.kind,
                        checked.key,
                        checked.safe_value,
                        checked.value_digest,
                        checked.provenance_ref,
                        checked.source_digest,
                        checked.consent_ref,
                        consent_id,
                        checked.legal_basis,
                        checked.confidence,
                        checked.status,
                        list(checked.quarantine_reasons),
                        conflict_id,
                        conflict_version,
                        checked.proposed_at,
                        checked.expires_at,
                    ),
                )
                if cur.fetchone() is None:
                    cur.execute(
                        "SELECT status,version,conflicts_with FROM agent_soft_memories "
                        "WHERE tenant_id=%s AND user_id=%s AND agent_name=%s AND id=%s",
                        (
                            namespace.tenant_id,
                            namespace.user_id,
                            namespace.agent_name,
                            proposal_id,
                        ),
                    )
                    replay = cur.fetchone()
                    if replay is None:
                        raise MemoryConflict("concurrent memory proposal was not recoverable")
                    return MemoryMutation(
                        proposal_id,
                        replay["status"],
                        replay["version"],
                        str(replay["conflicts_with"])
                        if replay["conflicts_with"] is not None
                        else None,
                    )
                self._event(
                    cur,
                    namespace,
                    memory_id=proposal_id,
                    event_name=checked.status,
                    actor_id=namespace.user_id,
                    version=1,
                    details={"quarantine_reasons": checked.quarantine_reasons},
                )
        return MemoryMutation(proposal_id, checked.status, 1, conflict_id)

    def approve(
        self,
        namespace: MemoryNamespace,
        memory_id: str,
        *,
        expected_version: int,
        approver_id: str,
        approval_ref: str,
        now: datetime | None = None,
    ) -> MemoryMutation:
        approved_at = _now(now)
        approver_id = _text(approver_id, "approver_id", maximum=100)
        if approver_id != namespace.user_id:
            raise InvalidValue("only the memory subject may approve soft memory")
        approval_ref = _ref(approval_ref, "approval_ref")
        approval_id = _approval_id(approval_ref)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(namespace.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._locked(cur, namespace, memory_id)
                if (
                    row is None
                    or row["status"] != "proposed"
                    or row["version"] != expected_version
                    or row["expires_at"] <= approved_at
                    or not row["requires_approval"]
                ):
                    raise MemoryConflict("memory candidate is not approvable")
                self._require_live_consent(cur, namespace, str(row["consent_record_id"]))
                cur.execute(
                    "SELECT 1 FROM approval_requests WHERE tenant_id=%s AND id=%s "
                    "AND target_kind='soft_memory' AND target_id=%s AND action_hash=%s "
                    "AND status='approved' AND decided_by=%s",
                    (
                        namespace.tenant_id,
                        approval_id,
                        memory_id,
                        row["value_digest"],
                        namespace.user_id,
                    ),
                )
                if cur.fetchone() is None:
                    raise MemoryConflict("memory approval is missing or bound to another proposal")
                cur.execute(
                    "SELECT id,version FROM agent_soft_memories WHERE tenant_id=%s "
                    "AND user_id=%s AND agent_name=%s AND memory_kind=%s AND memory_key=%s "
                    "AND status='active' FOR UPDATE",
                    (
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        row["memory_kind"],
                        row["memory_key"],
                    ),
                )
                active = cur.fetchone()
                conflict_id = str(row["conflicts_with"]) if row["conflicts_with"] else None
                if conflict_id is None:
                    if active is not None:
                        raise MemoryConflict("memory key gained an active value after proposal")
                elif (
                    active is None
                    or str(active["id"]) != conflict_id
                    or active["version"] != row["conflicts_with_version"]
                ):
                    raise MemoryConflict("memory conflict target changed after proposal")
                if active is not None:
                    cur.execute(
                        "UPDATE agent_soft_memories SET status='superseded',version=version+1 "
                        "WHERE tenant_id=%s AND id=%s AND version=%s",
                        (namespace.tenant_id, active["id"], active["version"]),
                    )
                cur.execute(
                    "UPDATE agent_soft_memories SET status='active',approved_at=%s,"
                    "approved_by=%s,approval_ref=%s,approval_request_id=%s,version=version+1 "
                    "WHERE tenant_id=%s AND id=%s AND version=%s RETURNING version",
                    (
                        approved_at,
                        approver_id,
                        approval_ref,
                        approval_id,
                        namespace.tenant_id,
                        memory_id,
                        expected_version,
                    ),
                )
                version = cur.fetchone()["version"]
                self._event(
                    cur,
                    namespace,
                    memory_id=memory_id,
                    event_name="approved",
                    actor_id=approver_id,
                    version=version,
                    details={"approval_ref": approval_ref},
                )
        return MemoryMutation(memory_id, "active", version, conflict_id)

    def retrieve(
        self, namespace: MemoryNamespace, *, now: datetime | None = None
    ) -> tuple[MemoryContextItem, ...]:
        current = _now(now)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(namespace.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT m.id,m.version,m.memory_kind,m.memory_key,m.value,m.expires_at,"
                    "m.provenance_ref,m.confidence FROM agent_soft_memories m "
                    "JOIN consent_records c "
                    "ON c.id=m.consent_record_id AND c.tenant_id=m.tenant_id "
                    "AND c.subject_id=m.user_id::text AND c.purpose='agent_soft_memory' "
                    "AND c.channel='agent' AND c.status='granted' "
                    "JOIN approval_requests a ON a.id=m.approval_request_id "
                    "AND a.tenant_id=m.tenant_id AND a.status='approved' "
                    "AND a.target_kind='soft_memory' AND a.target_id=m.id::text "
                    "AND a.action_hash=m.value_digest AND a.decided_by=m.user_id "
                    "WHERE m.tenant_id=%s AND m.user_id=%s "
                    "AND m.agent_name=%s AND m.status='active' AND m.approved_at IS NOT NULL "
                    "AND m.consent_withdrawn_at IS NULL AND m.expires_at>%s "
                    "ORDER BY m.memory_kind,m.memory_key,m.id",
                    (
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        current,
                    ),
                )
                rows = cur.fetchall()
        items: list[MemoryContextItem] = []
        for row in rows:
            value = row["value"]
            if not isinstance(value, str) or memory_value_quarantine_reasons(value):
                raise MemoryIntegrityError("active soft memory failed read-side sanitization")
            items.append(
                MemoryContextItem(
                    ref=f"memory:{row['id']}:v{row['version']}",
                    kind=row["memory_kind"],
                    key=row["memory_key"],
                    value=value,
                    expires_at=row["expires_at"],
                    provenance_ref=row["provenance_ref"],
                    confidence=float(row["confidence"]),
                )
            )
        return tuple(items)

    def delete(
        self,
        namespace: MemoryNamespace,
        memory_id: str,
        *,
        expected_version: int,
        actor_id: str,
        reason: str,
        now: datetime | None = None,
    ) -> MemoryMutation:
        timestamp = _now(now)
        actor_id = _text(actor_id, "actor_id", maximum=100)
        if actor_id != namespace.user_id:
            raise InvalidValue("only the memory subject may delete soft memory")
        reason = _text(reason, "reason")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(namespace.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._locked(cur, namespace, memory_id)
                if (
                    row is None
                    or row["version"] != expected_version
                    or row["status"]
                    in {
                        "tombstoned",
                        "expired",
                    }
                ):
                    raise MemoryConflict("memory delete version/status conflict")
                cur.execute(
                    "UPDATE agent_soft_memories SET status='tombstoned',tombstoned_at=%s,"
                    "tombstone_reason=%s,version=version+1 WHERE tenant_id=%s AND id=%s "
                    "RETURNING version",
                    (timestamp, reason, namespace.tenant_id, memory_id),
                )
                version = cur.fetchone()["version"]
                self._event(
                    cur,
                    namespace,
                    memory_id=memory_id,
                    event_name="deleted",
                    actor_id=actor_id,
                    version=version,
                    details={"reason": reason},
                )
        return MemoryMutation(memory_id, "tombstoned", version)

    def withdraw_consent(
        self,
        namespace: MemoryNamespace,
        *,
        consent_ref: str,
        actor_id: str,
        now: datetime | None = None,
    ) -> int:
        consent_ref = _ref(consent_ref, "consent_ref")
        actor_id = _text(actor_id, "actor_id", maximum=100)
        if actor_id != namespace.user_id:
            raise InvalidValue("only the memory subject may withdraw memory consent")
        timestamp = _now(now)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(namespace.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "UPDATE agent_soft_memories SET status='tombstoned',"
                    "consent_withdrawn_at=%s,tombstoned_at=%s,"
                    "tombstone_reason='consent withdrawal',version=version+1 "
                    "WHERE tenant_id=%s AND user_id=%s AND agent_name=%s AND consent_ref=%s "
                    "AND status IN ('proposed','quarantined','active') RETURNING id,version",
                    (
                        timestamp,
                        timestamp,
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        consent_ref,
                    ),
                )
                rows = cur.fetchall()
                for row in rows:
                    self._event(
                        cur,
                        namespace,
                        memory_id=str(row["id"]),
                        event_name="consent_withdrawn",
                        actor_id=actor_id,
                        version=row["version"],
                        details={"consent_ref": consent_ref},
                    )
        return len(rows)

    def export_user(self, namespace: MemoryNamespace) -> tuple[dict[str, Any], ...]:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(namespace.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id,agent_name,memory_kind,memory_key,value,value_digest,"
                    "provenance_ref,consent_ref,legal_basis,confidence,status,"
                    "quarantine_reasons,proposed_at,expires_at,approved_at,tombstoned_at,"
                    "consent_withdrawn_at,version FROM agent_soft_memories "
                    "WHERE tenant_id=%s AND user_id=%s AND agent_name=%s ORDER BY proposed_at,id",
                    (namespace.tenant_id, namespace.user_id, namespace.agent_name),
                )
                return tuple(dict(row) for row in cur.fetchall())

    def sweep_expired(self, tenant_id: str, *, now: datetime | None = None) -> int:
        tenant_id = _text(tenant_id, "tenant_id", maximum=100)
        timestamp = _now(now)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "UPDATE agent_soft_memories SET status='expired',version=version+1 "
                    "WHERE tenant_id=%s AND status IN ('proposed','active') AND expires_at<=%s "
                    "RETURNING id,user_id,agent_name,version",
                    (tenant_id, timestamp),
                )
                rows = cur.fetchall()
                for row in rows:
                    self._event(
                        cur,
                        MemoryNamespace(tenant_id, str(row["user_id"]), row["agent_name"]),
                        memory_id=str(row["id"]),
                        event_name="expired",
                        actor_id="system",
                        version=row["version"],
                        details={},
                    )
        return len(rows)

    @staticmethod
    def _locked(cur: Any, namespace: MemoryNamespace, memory_id: str) -> Any:
        cur.execute(
            "SELECT * FROM agent_soft_memories WHERE tenant_id=%s AND user_id=%s "
            "AND agent_name=%s AND id=%s FOR UPDATE",
            (namespace.tenant_id, namespace.user_id, namespace.agent_name, memory_id),
        )
        return cur.fetchone()

    @staticmethod
    def _require_live_consent(cur: Any, namespace: MemoryNamespace, consent_id: str) -> None:
        cur.execute(
            "SELECT 1 FROM consent_records WHERE tenant_id=%s AND id=%s "
            "AND subject_id=%s AND purpose='agent_soft_memory' AND channel='agent' "
            "AND status='granted'",
            (namespace.tenant_id, consent_id, namespace.user_id),
        )
        if cur.fetchone() is None:
            raise MemoryConflict(
                "memory consent is missing, revoked, or belongs to another subject"
            )

    @staticmethod
    def _event(
        cur: Any,
        namespace: MemoryNamespace,
        *,
        memory_id: str,
        event_name: str,
        actor_id: str,
        version: int,
        details: dict[str, Any],
    ) -> None:
        event_id = str(
            uuid5(NAMESPACE_URL, f"store-os:soft-memory-event:{memory_id}:{event_name}:{version}")
        )
        cur.execute(
            "INSERT INTO agent_soft_memory_events("
            "id,tenant_id,user_id,memory_id,event_name,actor_id,event_ref,details) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
            (
                event_id,
                namespace.tenant_id,
                namespace.user_id,
                memory_id,
                event_name,
                actor_id,
                f"memory:{memory_id}:v{version}",
                Jsonb(details),
            ),
        )
