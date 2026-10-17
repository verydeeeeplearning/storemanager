"""Tenant-scoped proposal and durable-run approval Inbox adapter."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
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
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_contact_preview import ManagerContactApprovalPreview
from src.domain.services.staff_contact_binding import StaffContactApprovalPreview
from src.domain.value_objects.enums import Role
from src.domain.value_objects.identifiers import TenantId
from src.infrastructure.api.authz import (
    active_membership_store_ids,
    is_tenant_wide,
    require_store_exists,
)
from src.infrastructure.kernel.approval_reader import (
    ApprovalNotFound,
    ApprovalStateConflict,
    PostgresApprovalProcessor,
    manager_contact_preview_from_approval,
)
from src.infrastructure.persistence.manager_staff_contact import PostgresManagerStaffContacts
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
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return value, hashlib.sha256(canonical.encode()).hexdigest()


def _parse_item_id(value: str) -> tuple[InboxKind, str]:
    try:
        prefix, raw_id = value.split(":", 1)
        parsed = UUID(raw_id)
    except (AttributeError, ValueError) as exc:
        raise InvalidValue("approval item id must be proposal:<uuid> or approval:<uuid>") from exc
    if prefix not in {"proposal", "approval"} or str(parsed) != raw_id.lower():
        raise InvalidValue("approval item id must be proposal:<uuid> or approval:<uuid>")
    return ("proposal" if prefix == "proposal" else "run"), str(parsed)


def _validate_preview_hash(value: str) -> None:
    if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise InvalidValue("expected_preview_hash must be a lowercase SHA-256 digest")


def _unavailable_contact_review(row: dict[str, Any]) -> dict[str, Any]:
    """Approval-list-authorized metadata only; never disclose failed source details."""
    metadata = {
        key: row[key]
        for key in (
            "id",
            "kind",
            "source",
            "store_name",
            "target_kind",
            "required_role",
            "created_at",
            "preview_hash",
        )
        if key in row
    }
    preview_ref = row.get("preview_ref")
    public_ref = (
        preview_ref
        if isinstance(preview_ref, str)
        and re.fullmatch(r"manager-contact:v[123]:sha256:[0-9a-f]{64}", preview_ref)
        else None
    )
    return {
        **metadata,
        "review_state": "unavailable",
        "action_preview": "연락 요청의 현재 근거를 확인하지 못했습니다.",
        "manager_contact_preview": None,
        "manager_contact_semantic_hash": None,
        "preview_ref": public_ref,
    }


class PostgresProductApprovalService:
    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        manager_contact_owner: PostgresManagerStaffContacts | None = None,
        manager_contact_review_guard: Callable[
            [Any, ProductIdentity, ManagerContactApprovalPreview | StaffContactApprovalPreview],
            None,
        ]
        | None = None,
    ) -> None:
        if manager_contact_owner is not None and not isinstance(
            manager_contact_owner, PostgresManagerStaffContacts
        ):
            raise PermissionDenied("contact review needs the actual current-source owner")
        self._connect = conn_factory
        self._manager_contact_review_guard = manager_contact_review_guard
        self._manager_contact_owner = manager_contact_owner

    def stage(self, identity: ProductIdentity, action: ProductAction) -> StagedProductAction:
        """Persist a non-effectful product proposal; never create a run or outbox job."""

        return stage_product_action(
            identity=identity,
            action=action,
            persist=lambda row: self._persist(identity, row),
        )

    @staticmethod
    def _active_store_scope(
        cur: Any, identity: ProductIdentity, *, honor_active_store: bool = True
    ) -> tuple[bool, tuple[str, ...]]:
        """이 세션이 볼 수 있는 매장 범위. `(tenant_wide, store_ids)`.

        🔒 **선택된 활성 매장이 tenant-wide 를 이긴다** (2026-08-17). 다점포 점주는 매장을
        골라서 일하고 그 선택이 JWT `identity.store_id` 로 실려 온다. 점주를 tenant-wide 로
        올리면서 이 자리를 손대지 않았더니 **고른 매장이 통째로 무시**됐다 — 2호점을
        고르고 들어가도 승인함에 1호점 건이 섞여 나오고, 그것을 승인할 수도 있었다.
        `test_owner_inbox_and_decision_are_cross_store_isolated` 가 이것을 잡았다.

        ⚠️ **모든 목록이 이래야 하는 것은 아니다.** 매장 **스위처**가 쓰는 목록
        (`list_stores`)은 반대로 선택을 무시하고 전부 보여야 한다 — 고른 매장만 보이면
        다른 매장으로 옮겨갈 방법이 없어진다. 그 메서드의 docstring 이 이미
        *"JWT store_id is only a hint"* 라고 적어 뒀고, 이 규칙을 공용 헬퍼에 넣었더니
        **그 계약을 어겼다**(`test_multi_store_owner_can_select_active_store...` 가 잡았다).
        그래서 `honor_active_store=False` 로 명시적으로 끄게 두었다 — 기본값을 조용히
        따르는 대신 **호출부가 어느 쪽인지 밝히게** 한다.
        """
        stores = active_membership_store_ids(cur, identity)
        tenant_wide = is_tenant_wide(identity)
        if not tenant_wide and not stores:
            raise PermissionDenied("active store membership is required")
        if honor_active_store and identity.store_id is not None:
            if not tenant_wide:
                # 멤버십 행 자체가 테넌트의 store 를 FK 로 가리키므로 실재 확인이 따라온다.
                if identity.store_id not in stores:
                    raise PermissionDenied("store is outside the active membership scope")
            else:
                # 🔒 tenant-wide 는 멤버십 목록으로 걸러지지 않는다. 그래서 **여기서 테넌트
                #    경계를 직접 확인해야 한다** — 처음 이 분기를 쓸 때 이것을 빠뜨려,
                #    남의 테넌트 매장 UUID 를 들고 와도 통과한 뒤 FK 위반으로만 죽었다.
                #    DB 오류는 인가 판정이 아니다(다른 경로엔 FK 가 없을 수도 있다).
                require_store_exists(cur, identity, identity.store_id)
            return False, (identity.store_id,)
        return tenant_wide, stores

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
                self._require_store_access(tenant_wide, allowed_stores, identity.store_id)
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
                        "SELECT * FROM pending_writes WHERE tenant_id=%s AND idempotency_key=%s",
                        (identity.tenant_id, row["idempotency_key"]),
                    )
                    pending = cur.fetchone()
                assert pending is not None
                stored_preview = pending["diff"] if isinstance(pending["diff"], dict) else {}
                if (
                    pending["kind"] != "product_proposal"
                    or (str(pending["store_id"]) if pending["store_id"] is not None else None)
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
        """List selectable stores from active membership; JWT store_id is only a hint.

        🔒 `honor_active_store=False` 가 그 "hint" 를 코드로 만든 것이다 — 여기서 선택을
        존중하면 **고른 매장 하나만 나와 스위처가 스스로를 잠근다.**
        """

        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                tenant_wide, allowed_stores = self._active_store_scope(
                    cur, identity, honor_active_store=False
                )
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
                    "AND (target<>'manager_memory' OR %s) "
                    "ORDER BY created_at ASC LIMIT 100",
                    (tenant_wide, list(allowed_stores), identity.role in {"owner", "hq_admin"}),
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
                    # 🔴 예전에는 `target_kind` 를 이 칸으로 내보냈다 (PLAN_54 C3 Phase 6) —
                    #    즉 점주가 읽는 "내용" 이 도구 이름(`agent_execute`)이었다.
                    # 🔒 NULL 이면 NULL 로 돌려준다. `target_kind` 로 채우면 "설명이
                    #    없다" 와 "설명이 이것이다" 가 화면에서 구별되지 않는다 —
                    #    화면은 NULL 을 받으면 "내용 미기재" 라고 말한다.
                    "approval.created_at, approval.action_preview, "
                    "approval.preview_hash, approval.preview_ref, "
                    "approval.execute_before, approval.manager_contact_preview, "
                    "approval.manager_contact_semantic_hash, "
                    "approval.requester_actor_id::text AS requester_actor_id "
                    "FROM approval_requests approval "
                    "JOIN graph_runs run ON run.tenant_id=approval.tenant_id "
                    "AND run.run_id=approval.run_id "
                    "WHERE approval.status='pending' "
                    # A native staff contact is prepared by a run that has no park to resume,
                    # so its pending approval is listed while the run is live or completed.
                    "AND (run.status='waiting_approval' OR (approval.target_kind="
                    "'manager_prepare_staff_contact' AND run.status IN ('running','completed'))) "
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
                runs = []
                for row in cur.fetchall():
                    try:
                        contact_preview = manager_contact_preview_from_approval(
                            row, tenant_id=identity.tenant_id
                        )
                        if contact_preview is not None:
                            if self._manager_contact_owner is not None:
                                self._manager_contact_owner.validate_review_in_transaction(
                                    cur, identity, str(row["id"]).removeprefix("approval:")
                                )
                            elif self._manager_contact_review_guard is not None:
                                self._manager_contact_review_guard(cur, identity, contact_preview)
                            else:
                                raise PermissionDenied(
                                    "current contact review guard is unavailable"
                                )
                            row["manager_contact_preview"] = contact_preview.to_payload()
                            row["execute_before"] = contact_preview.review_expires_at.isoformat()
                            row["review_state"] = "ready"
                        else:
                            for key in (
                                "manager_contact_preview",
                                "manager_contact_semantic_hash",
                                "execute_before",
                            ):
                                row.pop(key, None)
                    except (InvalidValue, PermissionDenied, ManagerContractConflict):
                        # SQL above already checks the current reviewer/list scope. Preserve
                        # only its operational metadata; source ACL does not grant raw scope.
                        row = _unavailable_contact_review(row)
                    runs.append(row)
                return proposals + runs

    def decide(
        self,
        identity: ProductIdentity,
        item_id: str,
        decision: Literal["approve", "reject"],
        expected_preview_hash: str,
    ) -> InboxKind:
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("approval decision requires owner, hq_admin, or store_manager")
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
            if decision == "approve":
                contact_preview = manager_contact_preview_from_approval(
                    approval, tenant_id=identity.tenant_id
                )
                if contact_preview is not None and self._manager_contact_owner is None:
                    if self._manager_contact_review_guard is None:
                        raise PermissionDenied(
                            "manager contact approval requires a configured current source guard"
                        )
                    try:
                        self._manager_contact_review_guard(cur, identity, contact_preview)
                    except ManagerContractConflict as exc:
                        raise ApprovalStateConflict(
                            "manager contact approval inputs changed; create a new review"
                        ) from exc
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

        processor = PostgresApprovalProcessor(
            self._connect,
            manager_contact_owner=self._manager_contact_owner,
            manager_contact_reviewer=identity if self._manager_contact_owner is not None else None,
        )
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
                    "SELECT status, proposer, preview_hash, store_id, target FROM pending_writes "
                    "WHERE id=%s AND kind='product_proposal' FOR UPDATE",
                    (proposal_id,),
                )
                proposal = cur.fetchone()
                if proposal is None:
                    raise ApprovalNotFound("proposal not found")
                if proposal["target"] == "manager_memory" and identity.role not in {
                    "owner",
                    "hq_admin",
                }:
                    raise PermissionDenied("behavior memory requires owner or HQ approval")
                self._require_store_access(
                    tenant_wide,
                    allowed_stores,
                    str(proposal["store_id"]) if proposal["store_id"] is not None else None,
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
