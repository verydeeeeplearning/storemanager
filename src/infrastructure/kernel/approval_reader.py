"""PostgresApprovalDecisionReader — run의 최신 승인 결정을 tri-state로 환원 (PLAN_38 F-D-3 6.1).

`ApprovalDecisionReader` 포트 구현. `approval_requests` 최신행(run_id별, created_at DESC)의 status를
'yes'/'no'/None으로 매핑해 GraphRunDriver의 `resume_resolver`에 공급한다(INV-3). RLS는 TenantScope
GUC로 강제(테넌트 격리). 시크릿/외부 의존은 composition root에서만 주입한다(infra 한정).
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Callable
from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.entities.core import Actor
from src.domain.value_objects.enums import Role
from src.domain.value_objects.run_state import RunStatus

ConnFactory = Callable[[], Connection]
ApprovalGuard = Callable[[Any, dict[str, Any]], None]


class ApprovalNotFound(LookupError):
    """The namespaced approval item does not exist in the caller tenant."""


class ApprovalStateConflict(RuntimeError):
    """The preview or pending state changed before the decision CAS."""


def _status_to_resume(status: str | None) -> str | None:
    """approval_requests.status → resume 신호. 미결/만료/취소/미존재는 None(interrupt 보존)."""
    if status == "approved":
        return "yes"
    if status == "rejected":
        return "no"
    return None


class PostgresApprovalDecisionReader:
    """ApprovalDecisionReader 포트 구현 — approval_requests 최신행을 tri-state로."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def decision_for_run(self, run_id: str, scope: Any) -> str | None:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status FROM approval_requests WHERE run_id = %s "
                    "ORDER BY created_at DESC LIMIT 1",
                    (run_id,),
                )
                row = cur.fetchone()
        return _status_to_resume(row["status"] if row else None)


# action_risk_tier CHECK는 R2~R4만 허용 — 승인이 필요한 write는 R2 이상. 미달은 R2로 클램프.
_APPROVAL_TIERS = {"R2", "R3", "R4"}
_APPROVER_ROLES = {Role.PLATFORM.value, Role.TENANT.value, Role.STORE_MGR.value}


def _approver_role(approver: Actor) -> str:
    role = str(approver.role)
    if role not in _APPROVER_ROLES:
        raise PermissionError(f"role {role} cannot approve")
    return role


def _satisfied_approval_roles(approver: Actor) -> frozenset[str]:
    """Derive role hierarchy from the trusted Actor; callers cannot elevate it."""

    role = _approver_role(approver)
    if role in {Role.PLATFORM.value, Role.TENANT.value}:
        return frozenset({"tenant", "store_mgr"})
    return frozenset({"store_mgr"})


def _validate_approver_scope(approver: Actor, scope: Any) -> None:
    if str(approver.role) != Role.PLATFORM.value and str(approver.tenant_id) != scope.tenant_id:
        raise PermissionError("approver tenant does not match approval scope")


class PostgresApprovalStager:
    """write run park 시 approval_requests 행을 **멱등 생성**한다 (PLAN_38 F-D-3 stage 노드).

    gate는 부작용 0(INV-5)이라 승인행 생성을 이 stage가 담당한다. idempotency_key=`approve:{run_id}`
    로 UNIQUE 충돌 시 기존 행 id를 반환(재구동·재시드에도 1행). graph_resumes FK 대상이 된다.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def __call__(self, run_id: str, scope: Any, tool_intent: dict[str, str] | None) -> str:
        intent = tool_intent or {}
        tier = intent.get("tier", "R2")
        if tier not in _APPROVAL_TIERS:
            tier = "R2"
        target_kind = intent.get("tool_name") or "capability_action"
        idem = f"approve:{run_id}"
        preview_ref = intent.get("preview_ref") or ""
        payload_ref = intent.get("payload_ref") or f"act:{run_id}"
        outbox_idempotency_key = intent.get("outbox_idempotency_key") or f"act:{run_id}"
        outbox_job_type = intent.get("job_type") or "capability_act"
        if not preview_ref or not payload_ref or not outbox_idempotency_key or not outbox_job_type:
            raise ValueError("approval requires immutable preview and outbox payload bindings")
        payload_hash = hashlib.sha256(payload_ref.encode()).hexdigest()
        required_role = intent.get("required_approval_role", "tenant")
        if required_role not in {"tenant", "store_mgr"}:
            raise ValueError("unsupported required approval role")
        preview = json.dumps(
            {
                "run_id": run_id,
                "tool_name": target_kind,
                "category": intent.get("category", ""),
                "tier": tier,
                "preview_ref": preview_ref,
                "payload_ref": payload_ref,
                "payload_hash": payload_hash,
                "outbox_job_type": outbox_job_type,
                "outbox_idempotency_key": outbox_idempotency_key,
                "store_id": intent.get("store_id", "") or None,
                "required_approval_role": required_role,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        preview_hash = hashlib.sha256(preview.encode()).hexdigest()
        action_hash = hashlib.sha256(
            f"{target_kind}\0{intent.get('idempotency_key', idem)}\0{payload_hash}\0"
            f"{outbox_idempotency_key}".encode()
        ).hexdigest()
        requester = intent.get("requester_actor_id", "")
        auth_type = intent.get("auth_type", "")
        caller_actor_id = intent.get("caller_actor_id", "")
        if auth_type not in {"platform_service_account", "on_behalf_of"}:
            raise ValueError("approval requester auth_type is required")
        if auth_type == "on_behalf_of" and not caller_actor_id:
            raise ValueError("on_behalf_of approval requires caller_actor_id")
        try:
            requester = str(UUID(requester))
            tool_call_id = str(UUID(intent.get("tool_call_id", "")))
        except ValueError as exc:
            raise ValueError("approval requester and tool_call_id must be UUIDs") from exc
        raw_store_id = intent.get("store_id", "")
        try:
            store_id = str(UUID(raw_store_id)) if raw_store_id else None
        except ValueError as exc:
            raise ValueError("approval store_id must be a UUID") from exc
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT store_id FROM graph_runs WHERE run_id=%s", (run_id,))
                graph_run = cur.fetchone()
                if graph_run is None:
                    raise ApprovalNotFound("approval run not found")
                graph_store_id = (
                    str(graph_run["store_id"]) if graph_run["store_id"] is not None else None
                )
                if graph_store_id != store_id:
                    raise ApprovalStateConflict("approval store does not match its durable run")
                cur.execute(
                    "INSERT INTO approval_requests(id, tenant_id, store_id, run_id, tool_call_id, "
                    "requester_actor_id, required_role, action_risk_tier, target_kind, target_id, "
                    "action_hash, preview_hash, preview_ref, payload_ref, payload_hash, "
                    "outbox_job_type, outbox_idempotency_key, idempotency_key, status) VALUES "
                    "(gen_random_uuid(), %(t)s, %(store_id)s, %(r)s, "
                    "%(tool_call_id)s, %(requester)s, "
                    "%(required_role)s, %(tier)s, %(tk)s, %(tid)s, %(ah)s, %(ph)s, "
                    "%(preview_ref)s, "
                    "%(payload_ref)s, %(payload_hash)s, %(outbox_job_type)s, "
                    "%(outbox_idempotency_key)s, %(idem)s, "
                    "'pending') "
                    "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING *",
                    {
                        "t": scope.tenant_id,
                        "store_id": store_id,
                        "r": run_id,
                        "tier": tier,
                        "requester": requester,
                        "tool_call_id": tool_call_id,
                        "required_role": required_role,
                        "tk": target_kind,
                        "tid": run_id,  # target_id(text) — run_id 파라미터(uuid)와 타입 분리
                        "ah": action_hash,
                        "ph": preview_hash,
                        "preview_ref": preview_ref,
                        "payload_ref": payload_ref,
                        "payload_hash": payload_hash,
                        "outbox_job_type": outbox_job_type,
                        "outbox_idempotency_key": outbox_idempotency_key,
                        "idem": idem,
                    },
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        "SELECT * FROM approval_requests WHERE tenant_id=%s AND idempotency_key=%s",
                        (scope.tenant_id, idem),
                    )
                    row = cur.fetchone()
                assert row is not None
                if (
                    str(row["run_id"]) != run_id
                    or (str(row["store_id"]) if row["store_id"] is not None else None) != store_id
                    or str(row["tool_call_id"]) != tool_call_id
                    or str(row["requester_actor_id"]) != requester
                    or row["required_role"] != required_role
                    or row["action_risk_tier"] != tier
                    or row["target_kind"] != target_kind
                    or row["target_id"] != run_id
                    or row["action_hash"] != action_hash
                    or row["preview_hash"] != preview_hash
                    or row["preview_ref"] != preview_ref
                    or row["payload_ref"] != payload_ref
                    or row["payload_hash"] != payload_hash
                    or row["outbox_job_type"] != outbox_job_type
                    or row["outbox_idempotency_key"] != outbox_idempotency_key
                ):
                    raise ApprovalStateConflict(
                        "approval idempotency replay changed its immutable envelope"
                    )
                return str(row["id"])


class PostgresApprovalProcessor:
    """승인 결정을 단일 트랜잭션으로 처리 — approval_requests.status + graph_runs 전이 원자화.

    deferrable ⑤(원자성): approve/reject가 두 테이블을 한 트랜잭션에서 갱신한다 — 부분 성공 시 둘 다
    롤백되어 RESUMING↔WAITING 바운스/strand(승인 표시됐는데 큐는 WAITING, 또는 그 역)를 막는다.
    deferrable ②: 거부는 WAITING_APPROVAL→APPROVAL_REJECTED(허용 terminal 전이)로 **직접 종료**해
    재claim 0(거부 run starvation 방지). 승인은 WAITING_APPROVAL→RESUMING(claimable)로 전이해
    다음 tick이 durable checkpoint에서 resume한다. graph_runs 가드(status=WAITING_APPROVAL)로
    미주차/종료 run의 오전이를 막고, approval 가드(status='pending')로 이중 처리를 막는다(멱등).
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def approve(
        self,
        approval_request_id: str,
        scope: Any,
        *,
        approver: Actor,
        expected_preview_hash: str | None = None,
        approval_guard: ApprovalGuard | None = None,
    ) -> None:
        self._decide(
            approval_request_id,
            scope,
            "approved",
            RunStatus.RESUMING.value,
            None,
            approver,
            expected_preview_hash,
            approval_guard,
        )

    def reject(
        self,
        approval_request_id: str,
        scope: Any,
        *,
        approver: Actor,
        expected_preview_hash: str | None = None,
        approval_guard: ApprovalGuard | None = None,
    ) -> None:
        self._decide(
            approval_request_id,
            scope,
            "rejected",
            RunStatus.APPROVAL_REJECTED.value,
            "approval_rejected",
            approver,
            expected_preview_hash,
            approval_guard,
        )

    def _decide(
        self,
        approval_request_id: str,
        scope: Any,
        approval_status: str,
        run_status: str,
        termination: str | None,
        approver: Actor,
        expected_preview_hash: str | None,
        approval_guard: ApprovalGuard | None,
    ) -> None:
        _validate_approver_scope(approver, scope)
        roles = _satisfied_approval_roles(approver)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status, requester_actor_id, required_role, run_id, "
                    "preview_hash, preview_ref, payload_ref, payload_hash, outbox_job_type, "
                    "outbox_idempotency_key, store_id "
                    "FROM approval_requests WHERE id=%s FOR UPDATE",
                    (approval_request_id,),
                )
                approval = cur.fetchone()
                if approval is None:
                    raise ApprovalNotFound("approval request not found")
                if approval_guard is not None:
                    approval_guard(cur, approval)
                if str(approval["requester_actor_id"]) == approver.id:
                    raise PermissionError("requester cannot approve their own run")
                if approval["required_role"] not in roles:
                    raise PermissionError("approval decision denied")
                if expected_preview_hash is not None and not hmac.compare_digest(
                    approval["preview_hash"], expected_preview_hash
                ):
                    raise ApprovalStateConflict("approval preview hash mismatch")
                if approval["status"] != "pending":
                    raise ApprovalStateConflict("approval request is no longer pending")
                payload_ref = approval["payload_ref"]
                payload_hash = approval["payload_hash"]
                job_type = approval["outbox_job_type"]
                idempotency_key = approval["outbox_idempotency_key"]
                if not all(
                    isinstance(value, str) and value
                    for value in (
                        approval["preview_ref"],
                        payload_ref,
                        payload_hash,
                        job_type,
                        idempotency_key,
                    )
                ):
                    raise ApprovalStateConflict("approval is missing immutable outbox bindings")
                if not hmac.compare_digest(
                    payload_hash, hashlib.sha256(payload_ref.encode()).hexdigest()
                ):
                    raise ApprovalStateConflict("approval payload hash mismatch")
                cur.execute(
                    "SELECT status, store_id FROM graph_runs WHERE run_id=%s FOR UPDATE",
                    (approval["run_id"],),
                )
                graph_run = cur.fetchone()
                if graph_run is None:
                    raise ApprovalStateConflict("approval run is missing")
                approval_store_id = (
                    str(approval["store_id"]) if approval["store_id"] is not None else None
                )
                graph_store_id = (
                    str(graph_run["store_id"]) if graph_run["store_id"] is not None else None
                )
                if graph_store_id != approval_store_id:
                    raise ApprovalStateConflict("approval store differs from its durable run")
                if graph_run["status"] != RunStatus.WAITING_APPROVAL.value:
                    raise ApprovalStateConflict("approval decision requires a waiting_approval run")
                cur.execute(
                    "UPDATE approval_requests SET status = %s, decided_at = now(), "
                    "decided_by = %s WHERE id = %s AND status = 'pending'",
                    (approval_status, approver.id, approval_request_id),
                )
                if cur.rowcount != 1:
                    raise ApprovalStateConflict("approval decision lost its CAS race")
                run_id = approval["run_id"]
                if approval_status == "approved":
                    cur.execute(
                        "INSERT INTO outbox(id, tenant_id, approval_request_id, idempotency_key, "
                        "job_type, payload_ref, status) "
                        "VALUES (gen_random_uuid(), %s, %s, %s, %s, %s, 'pending') "
                        "ON CONFLICT (approval_request_id) DO NOTHING RETURNING id, "
                        "idempotency_key, job_type, payload_ref",
                        (
                            scope.tenant_id,
                            approval_request_id,
                            idempotency_key,
                            job_type,
                            payload_ref,
                        ),
                    )
                    outbox = cur.fetchone()
                    if outbox is None:
                        cur.execute(
                            "SELECT id, idempotency_key, job_type, payload_ref "
                            "FROM outbox WHERE approval_request_id=%s FOR UPDATE",
                            (approval_request_id,),
                        )
                        outbox = cur.fetchone()
                    if outbox is None or (
                        outbox["idempotency_key"],
                        outbox["job_type"],
                        outbox["payload_ref"],
                    ) != (idempotency_key, job_type, payload_ref):
                        raise ApprovalStateConflict("approval-linked outbox binding conflict")
                cur.execute(
                    "UPDATE graph_runs SET status = %s, "
                    "termination_reason = COALESCE(%s, termination_reason), "
                    "lease_owner = NULL, lease_expires_at = NULL, "
                    "run_version = run_version + 1, updated_at = now() "
                    "WHERE run_id = %s AND status = %s",
                    (run_status, termination, run_id, RunStatus.WAITING_APPROVAL.value),
                )
                if cur.rowcount != 1:
                    raise ApprovalStateConflict("approval decision requires a waiting_approval run")
