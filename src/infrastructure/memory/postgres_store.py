"""Postgres/RLS adapter for governed soft preferences."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg.rows import dict_row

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
        actor_role: str = "subject",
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
            GucTenantScope(namespace.tenant_id, namespace.user_id, actor_role).apply(conn)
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
                    "AND expires_at>%s AND consent_withdrawn_at IS NULL",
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
                event_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:soft-memory-event:{proposal_id}:{checked.status}:1",
                    )
                )
                cur.execute(
                    "SELECT id,status,version,conflicts_with "
                    "FROM app.insert_soft_memory_proposal("
                    "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::numeric,"
                    "%s,%s,%s,%s,%s,%s)",
                    (
                        proposal_id,
                        event_id,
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
                inserted = cur.fetchone()
                if inserted is None:
                    raise MemoryConflict("concurrent memory proposal was not recoverable")
        return MemoryMutation(
            proposal_id,
            inserted["status"],
            inserted["version"],
            str(inserted["conflicts_with"])
            if inserted["conflicts_with"] is not None
            else None,
        )

    def approve(
        self,
        namespace: MemoryNamespace,
        memory_id: str,
        *,
        expected_version: int,
        approver_id: str,
        approval_ref: str,
        now: datetime | None = None,
        actor_role: str = "subject",
    ) -> MemoryMutation:
        approved_at = _now(now)
        approver_id = _text(approver_id, "approver_id", maximum=100)
        if approver_id != namespace.user_id:
            raise InvalidValue("only the memory subject may approve soft memory")
        approval_ref = _ref(approval_ref, "approval_ref")
        approval_id = _approval_id(approval_ref)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(namespace.tenant_id, namespace.user_id, actor_role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._get(cur, namespace, memory_id)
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
                conflict_id = str(row["conflicts_with"]) if row["conflicts_with"] else None
                event_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:soft-memory-event:{memory_id}:approved:{expected_version + 1}",
                    )
                )
                cur.execute(
                    "SELECT id,status,version,conflicts_with FROM app.activate_soft_memory("
                    "%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        memory_id,
                        expected_version,
                        approved_at,
                        approval_id,
                        approval_ref,
                        event_id,
                    ),
                )
                activated = cur.fetchone()
                if activated is None:
                    raise MemoryConflict("memory activation evidence or conflict changed")
        return MemoryMutation(memory_id, "active", activated["version"], conflict_id)

    def retrieve(
        self,
        namespace: MemoryNamespace,
        *,
        now: datetime | None = None,
        actor_role: str = "subject",
    ) -> tuple[MemoryContextItem, ...]:
        current = _now(now)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(namespace.tenant_id, namespace.user_id, actor_role).apply(conn)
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
        actor_role: str = "subject",
    ) -> MemoryMutation:
        timestamp = _now(now)
        actor_id = _text(actor_id, "actor_id", maximum=100)
        if actor_id != namespace.user_id:
            raise InvalidValue("only the memory subject may delete soft memory")
        reason = _text(reason, "reason")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(namespace.tenant_id, namespace.user_id, actor_role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._get(cur, namespace, memory_id)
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
                event_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:soft-memory-event:{memory_id}:deleted:{expected_version + 1}",
                    )
                )
                cur.execute(
                    "SELECT id,status,version FROM app.tombstone_soft_memory("
                    "%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        memory_id,
                        expected_version,
                        timestamp,
                        reason,
                        event_id,
                    ),
                )
                tombstoned = cur.fetchone()
                if tombstoned is None:
                    raise MemoryConflict("memory delete authority or version changed")
        return MemoryMutation(memory_id, "tombstoned", tombstoned["version"])

    def withdraw_consent(
        self,
        namespace: MemoryNamespace,
        *,
        consent_ref: str,
        actor_id: str,
        now: datetime | None = None,
        actor_role: str = "subject",
    ) -> int:
        consent_ref = _ref(consent_ref, "consent_ref")
        actor_id = _text(actor_id, "actor_id", maximum=100)
        if actor_id != namespace.user_id:
            raise InvalidValue("only the memory subject may withdraw memory consent")
        timestamp = _now(now)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(namespace.tenant_id, namespace.user_id, actor_role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id,version FROM app.withdraw_soft_memory_consent("
                    "%s,%s,%s,%s,%s)",
                    (
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        consent_ref,
                        timestamp,
                    ),
                )
                rows = cur.fetchall()
        return len(rows)

    def export_user(
        self, namespace: MemoryNamespace, *, actor_role: str = "subject"
    ) -> tuple[dict[str, Any], ...]:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(namespace.tenant_id, namespace.user_id, actor_role).apply(conn)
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
            GucTenantScope(
                tenant_id,
                "soft-memory-retention-worker",
                "platform_service_account",
            ).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id,user_id,agent_name,version "
                    "FROM app.expire_soft_memories(%s,%s)",
                    (tenant_id, timestamp),
                )
                rows = cur.fetchall()
                cur.execute(
                    "SELECT app.record_soft_memory_retention_success(%s,%s,%s)",
                    (tenant_id, timestamp, len(rows)),
                )
        return len(rows)

    def record_retention_failure(
        self,
        tenant_id: str,
        error_code: str,
        *,
        now: datetime | None = None,
    ) -> None:
        """Best-effort durable failure evidence written after a sweep rollback."""

        tenant_id = _text(tenant_id, "tenant_id", maximum=100)
        code = _text(error_code, "retention error code", maximum=120)
        if re.fullmatch(r"[A-Za-z0-9_.:-]+", code) is None:
            raise InvalidValue("retention error code must be a safe class-only code")
        timestamp = _now(now)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(
                tenant_id,
                "soft-memory-retention-worker",
                "platform_service_account",
            ).apply(conn)
            conn.execute(
                "SELECT app.record_soft_memory_retention_failure(%s,%s,%s)",
                (tenant_id, timestamp, code),
            )

    def retention_ready(self, *, max_age_seconds: int = 300) -> bool:
        """Return whether every tenant has fresh successful retention evidence."""

        if type(max_age_seconds) is not int or not 60 <= max_age_seconds <= 86_400:
            raise InvalidValue("retention max age must be an integer in [60, 86400]")
        with self._connect() as conn, conn.transaction():
            row = conn.execute(
                "SELECT app.soft_memory_retention_ready(%s)",
                (max_age_seconds,),
            ).fetchone()
        return bool(row and row[0] is True)

    @staticmethod
    def _get(cur: Any, namespace: MemoryNamespace, memory_id: str) -> Any:
        cur.execute(
            "SELECT * FROM agent_soft_memories WHERE tenant_id=%s AND user_id=%s "
            "AND agent_name=%s AND id=%s",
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
