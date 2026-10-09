"""Atomic owner memory, approval proposals and audit in the existing agent_store."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_memory import (
    ManagerMemory,
    MemoryCategory,
    MemoryReviewStatus,
    MemoryStatus,
    memory_digest,
    memory_preview,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.approval_proposal_identity import AGENT_PROPOSER_ACTOR_ID
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now

MEMORY_NAMESPACE = "manager_memory"
MEMORY_RECEIPT_NAMESPACE = "manager_memory_receipts"
MAX_STORE_MEMORIES = 100

if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerMemoryRepositoryPort

    def _assert_memory_repository_contract(
        adapter: PostgresManagerMemoryRepository,
    ) -> ManagerMemoryRepositoryPort:
        return adapter


def _payload(memory: ManagerMemory) -> dict[str, Any]:
    value = asdict(memory)
    value["category"] = memory.category.value
    value["status"] = memory.status.value
    for key in ("created_at", "updated_at", "expires_at"):
        value[key] = value[key].isoformat()
    return value


def _memory(value: dict[str, Any]) -> ManagerMemory:
    fields = dict(value)
    fields["category"] = MemoryCategory(fields["category"])
    fields["status"] = MemoryStatus(fields["status"])
    fields["review_status"] = MemoryReviewStatus(fields.get("review_status", "not_required"))
    for key in ("created_at", "updated_at", "expires_at"):
        fields[key] = datetime.fromisoformat(fields[key])
    return ManagerMemory(**fields)


class PostgresManagerMemoryRepository:
    def __init__(self, conn_factory: Callable[[], Connection]) -> None:
        self._connect = conn_factory

    @contextmanager
    def _transaction(self, access: ConversationAccess, store_id: str) -> Iterator[Any]:
        if access.role not in {"owner", "hq_admin"} or store_id not in access.authorized_store_ids:
            raise PermissionDenied("memory requires current owner access to the store")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, access, store_id)
                # One store has at most 100 memories. This also serializes first
                # writes, whose missing rows cannot be locked with FOR UPDATE.
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"manager-memory:{access.tenant_id}:{store_id}",),
                )
                yield cur

    @staticmethod
    def _get(cur: Any, tenant_id: str, store_id: str, memory_id: str) -> ManagerMemory | None:
        cur.execute(
            "SELECT value FROM agent_store WHERE tenant_id=%s "
            "AND namespace=%s AND key=%s FOR UPDATE",
            (tenant_id, [MEMORY_NAMESPACE, store_id], memory_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        memory = _memory(row["value"])
        if (
            memory.tenant_id != tenant_id
            or memory.store_id != store_id
            or memory.memory_id != memory_id
        ):
            raise PermissionDenied("memory payload differs from its storage scope")
        return memory

    @staticmethod
    def _put(
        cur: Any, tenant_id: str, namespace: list[str], key: str, value: dict[str, Any]
    ) -> None:
        cur.execute(
            "INSERT INTO agent_store(tenant_id,namespace,key,value) VALUES (%s,%s,%s,%s) "
            "ON CONFLICT(tenant_id,namespace,key) DO UPDATE "
            "SET value=EXCLUDED.value,updated_at=now()",
            (tenant_id, namespace, key, Jsonb(value)),
        )

    @staticmethod
    def _audit(
        cur: Any,
        access: ConversationAccess,
        store_id: str,
        operation: str,
        memory: ManagerMemory | None,
        now: datetime,
    ) -> None:
        evidence: dict[str, object] = {"store_id": store_id, "operation": operation}
        if memory is not None:
            evidence.update(
                memory_id=memory.memory_id, version=memory.version, category=memory.category.value
            )
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                access.tenant_id,
                access.actor_id,
                f"manager.memory.{operation}",
                memory.memory_id if memory else store_id,
                now,
                f"sha256:{memory_digest(evidence)}",
            ),
        )

    def _all(self, cur: Any, access: ConversationAccess, store_id: str) -> list[ManagerMemory]:
        cur.execute(
            "SELECT value FROM agent_store WHERE tenant_id=%s "
            "AND namespace=%s ORDER BY key FOR UPDATE",
            (access.tenant_id, [MEMORY_NAMESPACE, store_id]),
        )
        memories = [_memory(row["value"]) for row in cur.fetchall()]
        if any(
            item.tenant_id != access.tenant_id or item.store_id != store_id for item in memories
        ):
            raise PermissionDenied("memory payload differs from its storage scope")
        return memories

    @staticmethod
    def _delete_proposals(cur: Any, memory: ManagerMemory) -> None:
        # Product proposal previews are immutable. Delete the complete proposal
        # rather than retaining its text after an owner forgets the memory.
        cur.execute(
            "DELETE FROM pending_writes WHERE tenant_id=%s AND store_id=%s "
            "AND kind='product_proposal' AND target='manager_memory' AND diff->>'memory_id'=%s",
            (memory.tenant_id, memory.store_id, memory.memory_id),
        )

    def _retire(
        self,
        cur: Any,
        access: ConversationAccess,
        memory: ManagerMemory,
        *,
        now: datetime,
        operation: str,
    ) -> ManagerMemory:
        self._delete_proposals(cur, memory)
        retired = replace(
            memory,
            text="",
            status=MemoryStatus.FORGOTTEN,
            approval_id=None,
            preview_hash=None,
            review_status=MemoryReviewStatus.NOT_REQUIRED,
            version=memory.version + 1,
            updated_at=now,
        )
        self._put(
            cur,
            memory.tenant_id,
            [MEMORY_NAMESPACE, memory.store_id],
            memory.memory_id,
            _payload(retired),
        )
        self._audit(cur, access, memory.store_id, operation, retired, now)
        return retired

    def _purge(self, cur: Any, access: ConversationAccess, store_id: str, now: datetime) -> int:
        memories = self._all(cur, access, store_id)
        now = max(now, db_now(cur))
        expired = [
            item
            for item in memories
            if item.status is not MemoryStatus.FORGOTTEN and now >= item.expires_at
        ]
        for memory in expired:
            self._retire(cur, access, memory, now=now, operation="expired")
        return len(expired)

    def _replay(
        self,
        cur: Any,
        access: ConversationAccess,
        store_id: str,
        idempotency_key: str,
        request_hash: str,
    ) -> ManagerMemory | None:
        receipt_key = memory_digest({"actor_id": access.actor_id, "key": idempotency_key})
        cur.execute(
            "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
            (access.tenant_id, [MEMORY_RECEIPT_NAMESPACE, store_id], receipt_key),
        )
        row = cur.fetchone()
        if row is None:
            return None
        receipt = row["value"]
        if receipt.get("request_hash") != request_hash:
            raise ManagerContractConflict("memory idempotency key has another payload")
        memory = self._get(cur, access.tenant_id, store_id, receipt["memory_id"])
        if memory is None:
            raise ManagerContractConflict("memory receipt has no durable head")
        if memory.status is not MemoryStatus.FORGOTTEN and memory.version != receipt["version"]:
            raise ManagerContractConflict("memory replay has been superseded")
        return memory

    def _receipt(
        self,
        cur: Any,
        access: ConversationAccess,
        memory: ManagerMemory,
        idempotency_key: str,
        request_hash: str,
    ) -> None:
        key = memory_digest({"actor_id": access.actor_id, "key": idempotency_key})
        self._put(
            cur,
            access.tenant_id,
            [MEMORY_RECEIPT_NAMESPACE, memory.store_id],
            key,
            {
                "request_hash": request_hash,
                "memory_id": memory.memory_id,
                "version": memory.version,
            },
        )

    def _propose(self, cur: Any, memory: ManagerMemory) -> ManagerMemory:
        preview = memory_preview(memory)
        digest = memory_digest(preview)
        proposal_id = str(
            uuid5(NAMESPACE_URL, f"manager-memory-approval:{memory.memory_id}:{memory.version}")
        )
        cur.execute(
            "INSERT INTO pending_writes(id,tenant_id,store_id,kind,target,diff,proposer,"
            "rationale,status,actor_id,risk_tier,idempotency_key,preview_hash) "
            "VALUES (%s,%s,%s,'product_proposal','manager_memory',%s,%s,"
            "'owner approval required for behavior memory','pending',%s,'R2',%s,%s)",
            (
                proposal_id,
                memory.tenant_id,
                memory.store_id,
                Jsonb(preview),
                AGENT_PROPOSER_ACTOR_ID,
                AGENT_PROPOSER_ACTOR_ID,
                f"manager-memory:{memory.memory_id}:{memory.version}",
                digest,
            ),
        )
        return replace(
            memory,
            approval_id=proposal_id,
            preview_hash=digest,
            review_status=MemoryReviewStatus.PENDING,
        )

    def save(
        self,
        memory: ManagerMemory,
        access: ConversationAccess,
        *,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> ManagerMemory:
        if memory.tenant_id != access.tenant_id or memory.acting_for_actor_id != access.actor_id:
            raise PermissionDenied("memory author or tenant differs from its current caller")
        if memory.approval_id is not None or memory.status is MemoryStatus.FORGOTTEN:
            raise InvalidValue("memory write cannot supply an approval or a tombstone")
        with self._transaction(access, memory.store_id) as cur:
            self._purge(cur, access, memory.store_id, now)
            replay = self._replay(cur, access, memory.store_id, idempotency_key, request_hash)
            if replay is not None:
                return replay
            current = self._get(cur, access.tenant_id, memory.store_id, memory.memory_id)
            if current is None:
                if expected_version != 0 or memory.version != 1:
                    raise ManagerContractConflict("new memory requires version zero")
                count = sum(
                    item.status is not MemoryStatus.FORGOTTEN
                    for item in self._all(cur, access, memory.store_id)
                )
                if count >= MAX_STORE_MEMORIES:
                    raise ManagerContractConflict("store memory limit reached")
            elif (
                current.version != expected_version
                or current.status is MemoryStatus.FORGOTTEN
                or current.category is not memory.category
                or memory.version != expected_version + 1
            ):
                raise ManagerContractConflict("memory edit is stale or changes its category")
            if current is not None:
                self._delete_proposals(cur, current)
                memory = replace(memory, created_at=current.created_at)
            if memory.category is MemoryCategory.BEHAVIOR_RULE:
                memory = self._propose(cur, replace(memory, status=MemoryStatus.PENDING_APPROVAL))
            self._put(
                cur,
                memory.tenant_id,
                [MEMORY_NAMESPACE, memory.store_id],
                memory.memory_id,
                _payload(memory),
            )
            self._audit(cur, access, memory.store_id, "saved", memory, now)
            self._receipt(cur, access, memory, idempotency_key, request_hash)
            return memory

    @staticmethod
    def _review_status(cur: Any, memory: ManagerMemory, now: datetime) -> MemoryReviewStatus:
        if memory.approval_id is None or memory.preview_hash is None:
            return MemoryReviewStatus.STALE
        cur.execute(
            "SELECT * FROM pending_writes WHERE tenant_id=%s AND id=%s FOR SHARE",
            (memory.tenant_id, memory.approval_id),
        )
        approval = cur.fetchone()
        if approval is None or any(
            (
                approval["kind"] != "product_proposal",
                approval["target"] != "manager_memory",
                str(approval["store_id"]) != memory.store_id,
                approval["proposer"] != AGENT_PROPOSER_ACTOR_ID,
                approval["actor_id"] != AGENT_PROPOSER_ACTOR_ID,
                approval["risk_tier"] != "R2",
                approval["preview_hash"] != memory.preview_hash,
                approval["diff"] != memory_preview(memory),
            )
        ):
            return MemoryReviewStatus.STALE
        if approval["status"] == "pending":
            return (
                MemoryReviewStatus.PENDING
                if approval["decided_by"] is None and approval["decided_at"] is None
                else MemoryReviewStatus.STALE
            )
        if (
            approval["status"] not in {"approved", "rejected"}
            or approval["decided_by"] is None
            or approval["decided_by"] == AGENT_PROPOSER_ACTOR_ID
            or approval["decided_at"] is None
        ):
            return MemoryReviewStatus.STALE
        if not memory.updated_at <= approval["decided_at"] <= now:
            return MemoryReviewStatus.STALE
        if approval["status"] == "rejected":
            return MemoryReviewStatus.REJECTED
        cur.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id::text=%s "
            "AND role IN ('owner','hq_admin') AND status='active' FOR SHARE",
            (memory.tenant_id, approval["decided_by"]),
        )
        return (
            MemoryReviewStatus.APPROVED if cur.fetchone() is not None else MemoryReviewStatus.STALE
        )

    def list(
        self, access: ConversationAccess, *, store_id: str, for_context: bool, now: datetime
    ) -> tuple[ManagerMemory, ...]:
        with self._transaction(access, store_id) as cur:
            memories = self._all(cur, access, store_id)
            now = max(now, db_now(cur))
            projected = []
            for memory in memories:
                if memory.status is MemoryStatus.FORGOTTEN:
                    continue
                if now >= memory.expires_at:
                    self._retire(cur, access, memory, now=now, operation="expired")
                    continue
                if memory.category is MemoryCategory.BEHAVIOR_RULE:
                    review_status = self._review_status(cur, memory, now)
                    memory = replace(
                        memory,
                        status=MemoryStatus.ACTIVE
                        if review_status is MemoryReviewStatus.APPROVED
                        else MemoryStatus.PENDING_APPROVAL,
                        review_status=review_status,
                    )
                projected.append(memory)
            # Approval and membership locks can also wait. Validate expiry at
            # the final locked read boundary before returning any model data.
            now = max(now, db_now(cur))
            result = []
            for memory in projected:
                if now >= memory.expires_at:
                    self._retire(cur, access, memory, now=now, operation="expired")
                elif not for_context or memory.status is MemoryStatus.ACTIVE:
                    result.append(memory)
            self._audit(cur, access, store_id, "context_read" if for_context else "read", None, now)
            return tuple(result)

    def forget(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        memory_id: str,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> ManagerMemory:
        with self._transaction(access, store_id) as cur:
            replay = self._replay(cur, access, store_id, idempotency_key, request_hash)
            if replay is not None:
                return replay
            memory = self._get(cur, access.tenant_id, store_id, memory_id)
            if memory is None or memory.version != expected_version:
                raise ManagerContractConflict("memory deletion is stale")
            if memory.status is not MemoryStatus.FORGOTTEN:
                memory = self._retire(cur, access, memory, now=now, operation="forgotten")
            self._receipt(cur, access, memory, idempotency_key, request_hash)
            return memory

    def purge_expired(self, access: ConversationAccess, *, store_id: str, now: datetime) -> int:
        with self._transaction(access, store_id) as cur:
            return self._purge(cur, access, store_id, now)

    def purge_expired_for_tenant(self, *, tenant_id: str, now: datetime) -> int:
        """Internal retention job: destroy only expired content, without owner reads.

        This method is not in the model tools or HTTP service. A revoked or absent
        owner must not prevent the retention worker from destroying old content.
        The job supplies its trusted tenant inventory; RLS stays enabled.
        """
        count = 0
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT DISTINCT namespace[2] AS store_id FROM agent_store "
                    "WHERE tenant_id=%s AND namespace[1]=%s AND cardinality(namespace)=2 "
                    "AND value->>'status'<>'forgotten' AND (value->>'expires_at')::timestamptz<=%s",
                    (tenant_id, MEMORY_NAMESPACE, now),
                )
                store_ids = sorted(str(row["store_id"]) for row in cur.fetchall())
                for store_id in store_ids:
                    cur.execute(
                        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                        (f"manager-memory:{tenant_id}:{store_id}",),
                    )
                    cur.execute(
                        "SELECT key FROM agent_store WHERE tenant_id=%s AND namespace=%s "
                        "AND value->>'status'<>'forgotten' "
                        "AND (value->>'expires_at')::timestamptz<=%s",
                        (tenant_id, [MEMORY_NAMESPACE, store_id], now),
                    )
                    for row in cur.fetchall():
                        memory = self._get(cur, tenant_id, store_id, row["key"])
                        if (
                            memory is None
                            or memory.status is MemoryStatus.FORGOTTEN
                            or now < memory.expires_at
                        ):
                            continue
                        self._delete_proposals(cur, memory)
                        retired = replace(
                            memory,
                            text="",
                            status=MemoryStatus.FORGOTTEN,
                            approval_id=None,
                            preview_hash=None,
                            review_status=MemoryReviewStatus.NOT_REQUIRED,
                            version=memory.version + 1,
                            updated_at=now,
                        )
                        self._put(
                            cur,
                            tenant_id,
                            [MEMORY_NAMESPACE, store_id],
                            memory.memory_id,
                            _payload(retired),
                        )
                        evidence_hash = memory_digest(
                            {"memory_id": memory.memory_id, "version": retired.version}
                        )
                        cur.execute(
                            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref)"
                            "VALUES (%s,%s,NULL,'manager.memory.expired',%s,%s,%s)",
                            (
                                str(uuid4()),
                                tenant_id,
                                memory.memory_id,
                                now,
                                f"sha256:{evidence_hash}",
                            ),
                        )
                        count += 1
        return count
