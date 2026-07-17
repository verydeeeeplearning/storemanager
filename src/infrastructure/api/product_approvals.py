"""Tenant-scoped proposal and durable-run approval Inbox adapter."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Callable
from typing import Any, Literal
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import (
    ProductAction,
    ProductIdentity,
    StagedProductAction,
    stage_product_action,
)
from src.domain.entities.core import Actor
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.value_objects.enums import Role
from src.domain.value_objects.identifiers import TenantId
from src.infrastructure.kernel.approval_reader import (
    ApprovalNotFound,
    ApprovalStateConflict,
    PostgresApprovalProcessor,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.schedule_approval import (
    ScheduleApprovalStale,
    validate_schedule_approval_from_cursor,
)

ConnFactory = Callable[[], Connection]
InboxKind = Literal["proposal", "run"]


def _preview(row: dict[str, Any]) -> tuple[dict[str, Any], str]:
    value = {
        "store_id": row["store_id"],
        "surface": row["surface"],
        "action": row["action"],
        "risk_tier": row["risk_tier"],
        "external_effect": False,
    }
    canonical = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return value, hashlib.sha256(canonical.encode()).hexdigest()


def _parse_item_id(value: str) -> tuple[InboxKind, str]:
    try:
        prefix, raw_id = value.split(":", 1)
        parsed = UUID(raw_id)
    except (AttributeError, ValueError) as exc:
        raise InvalidValue(
            "approval item id must be proposal:<uuid> or approval:<uuid>"
        ) from exc
    if prefix not in {"proposal", "approval"} or str(parsed) != raw_id.lower():
        raise InvalidValue("approval item id must be proposal:<uuid> or approval:<uuid>")
    return ("proposal" if prefix == "proposal" else "run"), str(parsed)


def _validate_preview_hash(value: str) -> None:
    if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise InvalidValue("expected_preview_hash must be a lowercase SHA-256 digest")


class PostgresProductApprovalService:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def stage(self, identity: ProductIdentity, action: ProductAction) -> StagedProductAction:
        """Persist a non-effectful product proposal; never create a run or outbox job."""

        return stage_product_action(
            identity=identity,
            action=action,
            persist=lambda row: self._persist(identity, row),
        )

    @staticmethod
    def _active_store_scope(
        cur: Any, identity: ProductIdentity
    ) -> tuple[bool, tuple[str, ...]]:
        cur.execute(
            "SELECT store_id FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        rows = cur.fetchall()
        if not rows:
            raise PermissionDenied("active tenant membership is required")
        stores = tuple(str(row["store_id"]) for row in rows if row["store_id"] is not None)
        if identity.role == "hq_admin":
            return True, stores
        if not stores:
            raise PermissionDenied("active store membership is required")
        return False, stores

    @staticmethod
    def _require_store_access(
        tenant_wide: bool, allowed_stores: tuple[str, ...], store_id: str | None
    ) -> None:
        if not tenant_wide and (store_id is None or store_id not in allowed_stores):
            raise PermissionDenied("store is outside the active membership scope")

    def _persist(self, identity: ProductIdentity, row: dict[str, Any]) -> dict[str, Any]:
        scope = GucTenantScope(identity.tenant_id)
        preview, preview_hash = _preview(row)
        database_status = "pending" if row["status"] == "proposal_pending" else "accepted"
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                tenant_wide, allowed_stores = self._active_store_scope(cur, identity)
                self._require_store_access(
                    tenant_wide, allowed_stores, identity.store_id
                )
                cur.execute(
                    "INSERT INTO pending_writes(id, tenant_id, store_id, kind, target, "
                    "diff, proposer, "
                    "rationale, status, actor_id, risk_tier, idempotency_key, preview_hash) VALUES "
                    "(%s,%s,%s,'product_proposal',%s,%s,%s,'web/mobile proposal; no execution',"
                    "%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id, idempotency_key) "
                    "WHERE idempotency_key IS NOT NULL DO NOTHING RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        identity.store_id,
                        row["surface"],
                        Jsonb(preview),
                        identity.actor_id,
                        database_status,
                        identity.actor_id,
                        row["risk_tier"],
                        row["idempotency_key"],
                        preview_hash,
                    ),
                )
                pending = cur.fetchone()
                if pending is None:
                    cur.execute(
                        "SELECT * FROM pending_writes "
                        "WHERE tenant_id=%s AND idempotency_key=%s",
                        (identity.tenant_id, row["idempotency_key"]),
                    )
                    pending = cur.fetchone()
                assert pending is not None
                stored_preview = pending["diff"] if isinstance(pending["diff"], dict) else {}
                if (
                    pending["kind"] != "product_proposal"
                    or (
                        str(pending["store_id"])
                        if pending["store_id"] is not None
                        else None
                    )
                    != identity.store_id
                    or pending["target"] != row["surface"]
                    or stored_preview != preview
                    or pending["proposer"] != identity.actor_id
                    or pending["actor_id"] != identity.actor_id
                    or pending["risk_tier"] != row["risk_tier"]
                    or pending["preview_hash"] != preview_hash
                ):
                    raise InvalidValue("idempotency_key was already used for another proposal")
                return dict(pending)

    def list_stores(self, identity: ProductIdentity) -> list[dict[str, str]]:
        """List selectable stores from active membership; JWT store_id is only a hint."""

        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                tenant_wide, allowed_stores = self._active_store_scope(cur, identity)
                if tenant_wide:
                    cur.execute(
                        "SELECT id::text AS id, name FROM stores "
                        "WHERE tenant_id=%s ORDER BY name, id",
                        (identity.tenant_id,),
                    )
                else:
                    cur.execute(
                        "SELECT id::text AS id, name FROM stores "
                        "WHERE tenant_id=%s AND id=ANY(%s::uuid[]) ORDER BY name, id",
                        (identity.tenant_id, list(allowed_stores)),
                    )
                return list(cur.fetchall())

    def list_pending(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("approval queue requires owner, hq_admin, or store_manager")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                tenant_wide, allowed_stores = self._active_store_scope(cur, identity)
                cur.execute(
                    "SELECT 'proposal:' || id::text AS id, 'proposal' AS kind, "
                    "'product_proposal' AS source, "
                    "store_id::text, COALESCE((SELECT name FROM stores "
                    "WHERE stores.tenant_id=pending_writes.tenant_id "
                    "AND stores.id=pending_writes.store_id),'전체 매장') AS store_name, "
                    "target AS target_kind, id::text AS target_id, "
                    "risk_tier AS action_risk_tier, "
                    "'proposal_reviewer' AS required_role, status, created_at, "
                    "diff->>'action' AS action_preview, "
                    "preview_hash, proposer::text AS requester_actor_id FROM pending_writes "
                    "WHERE kind='product_proposal' AND status='pending' "
                    "AND (%s OR (store_id IS NOT NULL AND store_id=ANY(%s::uuid[]))) "
                    "ORDER BY created_at ASC LIMIT 100",
                    (tenant_wide, list(allowed_stores)),
                )
                proposals = list(cur.fetchall())
                cur.execute(
                    "SELECT 'approval:' || approval.id::text AS id, 'run' AS kind, "
                    "'runtime_approval' AS source, approval.store_id::text, "
                    "COALESCE((SELECT name FROM stores "
                    "WHERE stores.tenant_id=approval.tenant_id "
                    "AND stores.id=approval.store_id),'전체 매장') AS store_name, "
                    "approval.target_kind, approval.target_id, "
                    "approval.action_risk_tier, approval.required_role, approval.status, "
                    "approval.created_at, approval.target_kind AS action_preview, "
                    "approval.preview_hash, approval.preview_ref, "
                    "approval.requester_actor_id::text AS requester_actor_id "
                    "FROM approval_requests approval "
                    "JOIN graph_runs run ON run.tenant_id=approval.tenant_id "
                    "AND run.run_id=approval.run_id "
                    "WHERE approval.status='pending' "
                    "AND run.status='waiting_approval' "
                    "AND approval.preview_ref IS NOT NULL AND approval.preview_ref <> '' "
                    "AND approval.payload_ref IS NOT NULL AND approval.payload_ref <> '' "
                    "AND approval.payload_hash IS NOT NULL AND approval.payload_hash <> '' "
                    "AND approval.outbox_job_type IS NOT NULL AND approval.outbox_job_type <> '' "
                    "AND approval.outbox_idempotency_key IS NOT NULL "
                    "AND approval.outbox_idempotency_key <> '' "
                    "AND approval.requester_actor_id <> %s "
                    "AND approval.required_role=ANY(%s::text[]) "
                    "AND (%s OR (approval.store_id IS NOT NULL "
                    "AND approval.store_id=ANY(%s::uuid[]))) "
                    "ORDER BY approval.created_at ASC LIMIT 100",
                    (
                        identity.actor_id,
                        list(self._runtime_roles(identity)),
                        tenant_wide,
                        list(allowed_stores),
                    ),
                )
                return proposals + list(cur.fetchall())

    def decide(
        self,
        identity: ProductIdentity,
        item_id: str,
        decision: Literal["approve", "reject"],
        expected_preview_hash: str,
    ) -> InboxKind:
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied(
                "approval decision requires owner, hq_admin, or store_manager"
            )
        if decision not in {"approve", "reject"}:
            raise InvalidValue("decision must be approve or reject")
        _validate_preview_hash(expected_preview_hash)
        kind, record_id = _parse_item_id(item_id)
        if kind == "run":
            self._decide_runtime(identity, record_id, decision, expected_preview_hash)
        else:
            self._decide_proposal(identity, record_id, decision, expected_preview_hash)
        return kind

    @staticmethod
    def _runtime_roles(identity: ProductIdentity) -> tuple[str, ...]:
        if identity.role in {"owner", "hq_admin"}:
            return ("tenant", "store_mgr")
        if identity.role == "store_manager":
            return ("store_mgr",)
        raise PermissionDenied("runtime approval requires an authorized reviewer role")

    @staticmethod
    def _runtime_actor(identity: ProductIdentity) -> Actor:
        role = Role.TENANT if identity.role in {"owner", "hq_admin"} else Role.STORE_MGR
        return Actor(
            id=identity.actor_id,
            role=role,
            tenant_id=TenantId(identity.tenant_id),
        )

    def _decide_runtime(
        self,
        identity: ProductIdentity,
        approval_id: str,
        decision: Literal["approve", "reject"],
        expected_preview_hash: str,
    ) -> None:
        scope = GucTenantScope(identity.tenant_id)

        def _guard(cur: Any, approval: dict[str, Any]) -> None:
            tenant_wide, allowed_stores = self._active_store_scope(cur, identity)
            self._require_store_access(
                tenant_wide,
                allowed_stores,
                str(approval["store_id"]) if approval["store_id"] is not None else None,
            )
            if approval["required_role"] not in self._runtime_roles(identity):
                raise PermissionDenied("reviewer role does not satisfy runtime approval")
            try:
                validate_schedule_approval_from_cursor(
                    cur,
                    tenant_id=identity.tenant_id,
                    run_id=str(approval["run_id"]),
                    approval=approval,
                    lock_cycle=True,
                )
            except ScheduleApprovalStale as exc:
                raise ApprovalStateConflict(
                    "schedule approval inputs changed; create a new draft and approval"
                ) from exc

        processor = PostgresApprovalProcessor(self._connect)
        try:
            if decision == "approve":
                processor.approve(
                    approval_id,
                    scope,
                    approver=self._runtime_actor(identity),
                    expected_preview_hash=expected_preview_hash,
                    approval_guard=_guard,
                )
            else:
                processor.reject(
                    approval_id,
                    scope,
                    approver=self._runtime_actor(identity),
                    expected_preview_hash=expected_preview_hash,
                    approval_guard=_guard,
                )
        except PermissionError as exc:
            raise PermissionDenied("runtime approval decision is forbidden") from exc

    def _decide_proposal(
        self,
        identity: ProductIdentity,
        proposal_id: str,
        decision: Literal["approve", "reject"],
        expected_preview_hash: str,
    ) -> None:
        scope = GucTenantScope(identity.tenant_id)
        next_status = "approved" if decision == "approve" else "rejected"
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                tenant_wide, allowed_stores = self._active_store_scope(cur, identity)
                cur.execute(
                    "SELECT status, proposer, preview_hash, store_id FROM pending_writes "
                    "WHERE id=%s AND kind='product_proposal' FOR UPDATE",
                    (proposal_id,),
                )
                proposal = cur.fetchone()
                if proposal is None:
                    raise ApprovalNotFound("proposal not found")
                self._require_store_access(
                    tenant_wide,
                    allowed_stores,
                    str(proposal["store_id"])
                    if proposal["store_id"] is not None
                    else None,
                )
                if not hmac.compare_digest(proposal["preview_hash"], expected_preview_hash):
                    raise ApprovalStateConflict("proposal preview hash mismatch")
                if proposal["status"] != "pending":
                    raise ApprovalStateConflict("proposal is no longer pending")
                cur.execute(
                    "UPDATE pending_writes SET status=%s, decided_by=%s, decided_at=now() "
                    "WHERE id=%s AND kind='product_proposal' AND status='pending' "
                    "AND preview_hash=%s",
                    (next_status, identity.actor_id, proposal_id, expected_preview_hash),
                )
                if cur.rowcount != 1:
                    raise ApprovalStateConflict("proposal decision lost its CAS race")
