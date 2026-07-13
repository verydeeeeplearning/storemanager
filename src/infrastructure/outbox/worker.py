"""Approval/Outbox 멱등 디스패치 (PLAN_27 Task 3, PLAN_01 Phase 6, SPEC §5.5.2).

핵심 불변식:
  - side-effect는 승인 후 outbox dispatch에서만 (interrupt 전 외부호출 0).
  - approve(CAS) + outbox insert가 단일 트랜잭션 (원자성). outbox UNIQUE(approval_request_id)로
    중복 resume이 두 번째 job을 만들 수 없다.
  - outbox UNIQUE(tenant_id, idempotency_key)로 동일 키 1회만 enqueue → 1회 dispatch.
  - 실패 job은 retryable이면 재시도(attempts 상한 후 dead_letter), permanent면 즉시 dead_letter.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.entities.core import Actor
from src.domain.value_objects.enums import Role

ConnFactory = Callable[[], Connection]
# dispatcher(payload_ref) -> raw_response_ref. 실패는 아래 예외로 신호.
Dispatcher = Callable[..., str]

MAX_ATTEMPTS = 3
_APPROVER_ROLES = {Role.PLATFORM.value, Role.TENANT.value}


class RetryableDispatchError(Exception):
    """일시적 실패 — 재시도 대상(transient)."""


class PermanentDispatchError(Exception):
    """영구 실패 — 재시도 없이 dead_letter."""


class ApprovalNotApproved(Exception):
    """approved 상태가 아닌 approval을 enqueue 시도 — 미승인 side-effect 차단."""


def _call_dispatcher(
    dispatcher: Dispatcher,
    payload_ref: str,
    idempotency_key: str,
    tenant_id: str,
) -> str:
    try:
        sig = inspect.signature(dispatcher)
    except (TypeError, ValueError):
        return dispatcher(payload_ref)
    params = list(sig.parameters.values())
    accepts_varargs = any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in params)
    accepts_kwargs = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params)
    positional = [
        p
        for p in params
        if p.kind in {inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD}
    ]
    if accepts_varargs or len(positional) >= 3:
        return dispatcher(payload_ref, idempotency_key, tenant_id)
    if len(positional) >= 2:
        return dispatcher(payload_ref, idempotency_key)
    idempotency_param = sig.parameters.get("idempotency_key")
    if accepts_kwargs or (
        idempotency_param is not None
        and idempotency_param.kind
        in {inspect.Parameter.KEYWORD_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD}
    ):
        return dispatcher(payload_ref, idempotency_key=idempotency_key)
    return dispatcher(payload_ref)


class OutboxService:
    def __init__(self, conn_factory: ConnFactory, *, trace_hook: Any | None = None) -> None:
        self._connect = conn_factory
        self._trace_hook = trace_hook

    def approve_and_enqueue(
        self,
        *,
        approval_request_id: str,
        approver: Actor,
        job_type: str,
        payload_ref: str,
        idempotency_key: str,
        scope: Any,
    ) -> str:
        """approve(pending→approved) CAS + outbox insert를 단일 트랜잭션. 멱등.

        approved 상태가 된(또는 이미 approved인) 경우에만 enqueue한다. rejected/expired/
        cancelled/missing은 ApprovalNotApproved로 거부 — 미승인 side-effect를 차단한다.
        """
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            role = str(approver.role)
            if role not in _APPROVER_ROLES:
                raise ApprovalNotApproved(f"role {role} cannot approve")
            if role != Role.PLATFORM.value and str(approver.tenant_id) != scope.tenant_id:
                raise ApprovalNotApproved("approver tenant does not match approval scope")
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "UPDATE approval_requests SET status='approved', decided_at=now(), "
                    "decided_by=%s WHERE id=%s AND status='pending' "
                    "AND required_role=%s RETURNING id",
                    (approver.id, approval_request_id, role),
                )
                if cur.fetchone() is None:
                    # pending이 아니었음 — 이미 approved(중복 resume)만 enqueue 허용.
                    cur.execute(
                        "SELECT status, required_role FROM approval_requests WHERE id=%s",
                        (approval_request_id,),
                    )
                    cur_row = cur.fetchone()
                    if (
                        cur_row is None
                        or cur_row["status"] != "approved"
                        or cur_row["required_role"] != role
                    ):
                        status = cur_row["status"] if cur_row else "missing"
                        raise ApprovalNotApproved(
                            f"approval {approval_request_id} enqueue 불가 (status={status})"
                        )
                cur.execute(
                    "INSERT INTO outbox(id, tenant_id, approval_request_id, idempotency_key, "
                    "job_type, payload_ref, status) "
                    "VALUES (gen_random_uuid(), %s, %s, %s, %s, %s, 'pending') "
                    "ON CONFLICT (approval_request_id) DO NOTHING RETURNING id",
                    (scope.tenant_id, approval_request_id, idempotency_key, job_type, payload_ref),
                )
                row = cur.fetchone()
                if row is not None:
                    return str(row["id"])
                # 이미 enqueue됨(중복 resume) → 기존 outbox id 반환(2번째 job 생성 안 함).
                cur.execute(
                    "SELECT id FROM outbox WHERE approval_request_id=%s", (approval_request_id,)
                )
                existing = cur.fetchone()
                assert existing is not None
                return str(existing["id"])

    def enqueue(
        self, *, idempotency_key: str, job_type: str, payload_ref: str, scope: Any
    ) -> str | None:
        """동일 (tenant, idempotency_key)는 1회만 — 중복은 None 반환(side-effect 없음)."""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "INSERT INTO outbox(id, tenant_id, idempotency_key, job_type, payload_ref, "
                    "status) VALUES (gen_random_uuid(), %s, %s, %s, %s, 'pending') "
                    "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING id",
                    (scope.tenant_id, idempotency_key, job_type, payload_ref),
                )
                row = cur.fetchone()
                return str(row["id"]) if row is not None else None

    def approval_outbox_ref(self, run_id: str, scope: Any) -> str | None:
        """Return only the outbox row atomically bound to this approved runtime run."""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT o.id FROM outbox o "
                    "JOIN approval_requests a ON a.id = o.approval_request_id "
                    "WHERE a.run_id = %s AND a.status = 'approved' "
                    "ORDER BY o.created_at DESC LIMIT 1",
                    (run_id,),
                )
                row = cur.fetchone()
                return str(row["id"]) if row is not None else None

    def dispatch(
        self,
        scope: Any,
        dispatcher: Dispatcher,
        *,
        include_failed: bool = False,
        worker_id: str = "outbox-worker",
        lease_seconds: int = 300,
    ) -> int:
        """Claim jobs durably before external I/O and pass provider idempotency."""
        jobs = self._claim_dispatch_jobs(
            scope,
            include_failed=include_failed,
            worker_id=worker_id,
            lease_seconds=lease_seconds,
        )
        dispatched = 0
        for job in jobs:
            dispatched += self._dispatch_claimed(job, dispatcher, scope)
        return dispatched

    def _claim_dispatch_jobs(
        self,
        scope: Any,
        *,
        include_failed: bool,
        worker_id: str,
        lease_seconds: int,
    ) -> list[dict[str, Any]]:
        statuses = ["pending", "failed"] if include_failed else ["pending"]
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "UPDATE outbox SET status='leased', attempts=attempts+1, "
                    "lease_owner=%s, lease_expires_at=now() + make_interval(secs => %s) "
                    "WHERE id IN ("
                    "  SELECT candidate.id FROM outbox candidate "
                    "  WHERE (candidate.status = ANY(%s) "
                    "     OR (candidate.status='leased' AND candidate.lease_expires_at < now())) "
                    "    AND (candidate.approval_request_id IS NULL OR EXISTS ("
                    "      SELECT 1 FROM approval_requests approval "
                    "      JOIN graph_resumes resume ON resume.tenant_id = approval.tenant_id "
                    "        AND resume.approval_request_id = approval.id "
                    "      JOIN graph_runs run ON run.tenant_id = approval.tenant_id "
                    "        AND run.run_id = approval.run_id "
                    "      WHERE approval.tenant_id = candidate.tenant_id "
                    "        AND approval.id = candidate.approval_request_id "
                    "        AND approval.status = 'approved' "
                    "        AND resume.consumed_at IS NOT NULL "
                    "        AND run.status = 'completed'"
                    "    )) "
                    "  ORDER BY candidate.created_at FOR UPDATE SKIP LOCKED"
                    ") RETURNING *",
                    (worker_id, lease_seconds, statuses),
                )
                jobs = [dict(row) for row in cur.fetchall()]
                for job in jobs:
                    cur.execute(
                        "INSERT INTO driver_calls(tenant_id, outbox_id, idempotency_key, status) "
                        "VALUES (%s, %s, %s, 'started') "
                        "ON CONFLICT (tenant_id, idempotency_key) DO UPDATE SET "
                        "outbox_id=EXCLUDED.outbox_id, status='started'",
                        (scope.tenant_id, job["id"], job["idempotency_key"]),
                    )
                return jobs

    def _dispatch_claimed(self, job: dict[str, Any], dispatcher: Dispatcher, scope: Any) -> int:
        try:
            raw_ref = _call_dispatcher(
                dispatcher,
                str(job["payload_ref"]),
                str(job["idempotency_key"]),
                str(scope.tenant_id),
            )
        except PermanentDispatchError:
            finalized = self._finalize_dispatch(job, scope, status="dead_letter")
            if finalized and self._trace_hook is not None:
                self._trace_hook(job, "dead_letter", None)
            return 0
        except RetryableDispatchError:
            status = "dead_letter" if int(job["attempts"]) >= MAX_ATTEMPTS else "failed"
            finalized = self._finalize_dispatch(job, scope, status=status)
            if finalized and self._trace_hook is not None:
                self._trace_hook(job, status, None)
            return 0
        finalized = self._finalize_dispatch(job, scope, status="dispatched", raw_ref=raw_ref)
        if finalized and self._trace_hook is not None:
            self._trace_hook(job, "dispatched", raw_ref)
        return int(finalized)

    def _finalize_dispatch(
        self,
        job: dict[str, Any],
        scope: Any,
        *,
        status: str,
        raw_ref: str | None = None,
    ) -> bool:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE outbox SET status=%s, lease_owner=NULL, lease_expires_at=NULL "
                    "WHERE id=%s AND status='leased' AND lease_owner=%s AND attempts=%s",
                    (status, job["id"], job["lease_owner"], job["attempts"]),
                )
                if cur.rowcount != 1:
                    return False
                cur.execute(
                    "UPDATE driver_calls SET raw_response_ref=%s, normalized_ref=%s, status=%s "
                    "WHERE tenant_id=%s AND idempotency_key=%s",
                    (
                        raw_ref,
                        f"norm:{raw_ref}" if raw_ref is not None else None,
                        "ok" if status == "dispatched" else status,
                        scope.tenant_id,
                        job["idempotency_key"],
                    ),
                )
                return True

    def _legacy_dispatch(
        self, scope: Any, dispatcher: Dispatcher, *, include_failed: bool = False
    ) -> int:
        """pending(+옵션 failed) job을 멱등 dispatch. 성공 수를 반환."""
        statuses = ["pending", "failed"] if include_failed else ["pending"]
        dispatched = 0
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM outbox WHERE status = ANY(%s) ORDER BY created_at "
                    "FOR UPDATE SKIP LOCKED",
                    (statuses,),
                )
                jobs = cur.fetchall()
                for job in jobs:
                    dispatched += self._dispatch_one(cur, job, dispatcher, scope.tenant_id)
        return dispatched

    @staticmethod
    def _dispatch_one(cur: Any, job: dict[str, Any], dispatcher: Dispatcher, tenant_id: str) -> int:
        try:
            raw_ref = dispatcher(job["payload_ref"])
        except PermanentDispatchError:
            cur.execute(
                "UPDATE outbox SET status='dead_letter', attempts=attempts+1 WHERE id=%s",
                (job["id"],),
            )
            return 0
        except RetryableDispatchError:
            attempts = job["attempts"] + 1
            status = "dead_letter" if attempts >= MAX_ATTEMPTS else "failed"
            cur.execute(
                "UPDATE outbox SET status=%s, attempts=%s WHERE id=%s",
                (status, attempts, job["id"]),
            )
            return 0
        cur.execute(
            "UPDATE outbox SET status='dispatched', attempts=attempts+1 WHERE id=%s", (job["id"],)
        )
        # raw/normalized 분리 저장 (provider dedupe).
        cur.execute(
            "INSERT INTO driver_calls(tenant_id, outbox_id, idempotency_key, raw_response_ref, "
            "normalized_ref, status) VALUES (%s, %s, %s, %s, %s, 'ok') "
            "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING",
            (tenant_id, job["id"], job["idempotency_key"], raw_ref, f"norm:{raw_ref}"),
        )
        return 1

    def status_of(self, outbox_id: str, scope: Any) -> str:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute("SELECT status FROM outbox WHERE id=%s", (outbox_id,))
                row = cur.fetchone()
                assert row is not None
                return str(row[0])
