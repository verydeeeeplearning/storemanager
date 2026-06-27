"""PostgresApprovalDecisionReader — run의 최신 승인 결정을 tri-state로 환원 (PLAN_38 F-D-3 6.1).

`ApprovalDecisionReader` 포트 구현. `approval_requests` 최신행(run_id별, created_at DESC)의 status를
'yes'/'no'/None으로 매핑해 GraphRunDriver의 `resume_resolver`에 공급한다(INV-3). RLS는 TenantScope
GUC로 강제(테넌트 격리). 시크릿/외부 의존은 composition root에서만 주입한다(infra 한정).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from psycopg import Connection

from src.domain.entities.core import Actor
from src.domain.value_objects.enums import Role
from src.domain.value_objects.run_state import RunStatus

ConnFactory = Callable[[], Connection]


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
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT status FROM approval_requests WHERE run_id = %s "
                    "ORDER BY created_at DESC LIMIT 1",
                    (run_id,),
                )
                row = cur.fetchone()
        return _status_to_resume(row[0] if row else None)


# action_risk_tier CHECK는 R2~R4만 허용 — 승인이 필요한 write는 R2 이상. 미달은 R2로 클램프.
_APPROVAL_TIERS = {"R2", "R3", "R4"}
_APPROVER_ROLES = {Role.PLATFORM.value, Role.TENANT.value}


def _approver_role(approver: Actor) -> str:
    role = str(approver.role)
    if role not in _APPROVER_ROLES:
        raise PermissionError(f"role {role} cannot approve")
    return role


def _validate_approver_scope(approver: Actor, scope: Any) -> None:
    if (
        str(approver.role) != Role.PLATFORM.value
        and str(approver.tenant_id) != scope.tenant_id
    ):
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
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO approval_requests(id, tenant_id, run_id, tool_call_id, "
                    "requester_actor_id, required_role, action_risk_tier, target_kind, target_id, "
                    "action_hash, preview_hash, idempotency_key, status) VALUES "
                    "(gen_random_uuid(), %(t)s, %(r)s, gen_random_uuid(), gen_random_uuid(), "
                    "'tenant', %(tier)s, %(tk)s, %(tid)s, %(ah)s, %(ph)s, %(idem)s, 'pending') "
                    "ON CONFLICT (tenant_id, idempotency_key) "
                    "DO UPDATE SET run_id = EXCLUDED.run_id RETURNING id",
                    {
                        "t": scope.tenant_id,
                        "r": run_id,
                        "tier": tier,
                        "tk": target_kind,
                        "tid": run_id,  # target_id(text) — run_id 파라미터(uuid)와 타입 분리
                        "ah": f"action:{run_id}",
                        "ph": f"preview:{run_id}",
                        "idem": idem,
                    },
                )
                row = cur.fetchone()
                assert row is not None
                return str(row[0])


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

    def approve(self, approval_request_id: str, scope: Any, *, approver: Actor) -> None:
        self._decide(
            approval_request_id,
            scope,
            "approved",
            RunStatus.RESUMING.value,
            None,
            approver,
        )

    def reject(self, approval_request_id: str, scope: Any, *, approver: Actor) -> None:
        self._decide(
            approval_request_id,
            scope,
            "rejected",
            RunStatus.APPROVAL_REJECTED.value,
            "approval_rejected",
            approver,
        )

    def _decide(
        self,
        approval_request_id: str,
        scope: Any,
        approval_status: str,
        run_status: str,
        termination: str | None,
        approver: Actor,
    ) -> None:
        _validate_approver_scope(approver, scope)
        role = _approver_role(approver)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE approval_requests SET status = %s, decided_at = now(), "
                    "decided_by = %s WHERE id = %s AND status = 'pending' "
                    "AND required_role = %s RETURNING run_id",
                    (approval_status, approver.id, approval_request_id, role),
                )
                row = cur.fetchone()
                if row is None:
                    raise PermissionError("approval decision denied or no pending request")
                run_id = row[0]
                cur.execute(
                    "UPDATE graph_runs SET status = %s, "
                    "termination_reason = COALESCE(%s, termination_reason), "
                    "lease_owner = NULL, lease_expires_at = NULL, "
                    "run_version = run_version + 1, updated_at = now() "
                    "WHERE run_id = %s AND status = %s",
                    (run_status, termination, run_id, RunStatus.WAITING_APPROVAL.value),
                )
                if cur.rowcount != 1:
                    raise RuntimeError("approval decision requires a waiting_approval run")
