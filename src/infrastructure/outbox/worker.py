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
import logging
import re
from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.entities.core import Actor
from src.domain.value_objects.enums import Role
from src.domain.value_objects.manager import CancelOutcome
from src.infrastructure.observability.failure_signals import emit_outbox_dead_letter

_log = logging.getLogger(__name__)

ConnFactory = Callable[[], Connection]
# dispatcher(payload_ref) -> raw_response_ref. 실패는 아래 예외로 신호.
Dispatcher = Callable[..., str]

MAX_ATTEMPTS = 3
_APPROVER_ROLES = {Role.PLATFORM.value, Role.TENANT.value}
_TRACE_ERROR_SAFE = re.compile(r"[^A-Za-z0-9_.:-]")


class RetryableDispatchError(Exception):
    """일시적 실패 — 재시도 대상(transient)."""


class DeferredDispatchError(Exception):
    """A reconciliation wait that must not consume a provider attempt."""

    def __init__(self, code: str, *, retry_after: datetime) -> None:
        super().__init__(code)
        if retry_after.tzinfo is None:
            raise ValueError("retry_after must be timezone-aware")
        self.retry_after = retry_after.astimezone(UTC)


class PermanentDispatchError(Exception):
    """영구 실패 — 재시도 없이 dead_letter."""


class ApprovalNotApproved(Exception):
    """approved 상태가 아닌 approval을 enqueue 시도 — 미승인 side-effect 차단."""


def _trace_error_code(exc: Exception) -> str:
    """Return a bounded class-only code; exception messages may contain secrets."""

    class_name = _TRACE_ERROR_SAFE.sub("_", type(exc).__name__)[:100] or "Exception"
    return f"trace_hook:{class_name}"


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
    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        trace_hook: Any | None = None,
        tool_result_hook: Any | None = None,
        aggregate_worker: Any | None = None,
        enqueue_connection: Connection | None = None,
    ) -> None:
        self._connect = conn_factory
        self._trace_hook = trace_hook
        self._tool_result_hook = tool_result_hook
        self._aggregate_worker = aggregate_worker
        self._enqueue_connection = enqueue_connection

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
        manager contact 표식은 신뢰 가능한 source/잠금 배선 전까지 이 직접 경로에서 거부한다.
        """
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            role = str(approver.role)
            if role not in _APPROVER_ROLES:
                raise ApprovalNotApproved(f"role {role} cannot approve")
            if role != Role.PLATFORM.value and str(approver.tenant_id) != scope.tenant_id:
                raise ApprovalNotApproved("approver tenant does not match approval scope")
            with conn.cursor(row_factory=dict_row) as cur:
                # Inspect a stable row before any approval CAS or effect insertion.
                # This locks only approval, without adding a late/reversed Case lock.
                cur.execute(
                    "SELECT manager_contact_preview, manager_contact_semantic_hash, preview_ref "
                    "FROM approval_requests WHERE id=%s FOR UPDATE",
                    (approval_request_id,),
                )
                approval = cur.fetchone()
                if approval is None:
                    raise ApprovalNotApproved("approval request not found")
                if (
                    approval.get("manager_contact_preview") is not None
                    or approval.get("manager_contact_semantic_hash") is not None
                    or str(approval.get("preview_ref", "")).startswith("manager-contact:")
                ):
                    raise ApprovalNotApproved("manager contact approval is not enabled")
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
        self,
        *,
        idempotency_key: str,
        job_type: str,
        payload_ref: str,
        scope: Any,
        run_id: str | None = None,
    ) -> str | None:
        """동일 (tenant, idempotency_key)는 1회만 — 중복은 None 반환(side-effect 없음)."""
        with (
            (
                self._connect()
                if self._enqueue_connection is None
                else nullcontext(self._enqueue_connection)
            ) as conn,
            conn.transaction(),
        ):
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "INSERT INTO outbox(id, tenant_id, run_id, idempotency_key, job_type, "
                    "payload_ref, status) VALUES (gen_random_uuid(), %s, %s, %s, %s, %s, "
                    "'pending') "
                    "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING id",
                    (scope.tenant_id, run_id, idempotency_key, job_type, payload_ref),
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

    def request_cancel(
        self,
        outbox_id: str,
        scope: Any,
        *,
        now: datetime | None = None,
    ) -> CancelOutcome:
        effective_now = now or datetime.now(UTC)
        if effective_now.tzinfo is None or effective_now.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.request_cancel_in_transaction(
                    cur,
                    tenant_id=scope.tenant_id,
                    outbox_id=outbox_id,
                    now=effective_now.astimezone(UTC),
                )

    @staticmethod
    def request_cancel_in_transaction(
        cur: Any,
        *,
        tenant_id: str,
        outbox_id: str,
        now: datetime,
    ) -> CancelOutcome:
        """Cancel one generic job under the caller's existing PG transaction."""

        cur.execute(
            "SELECT * FROM outbox WHERE tenant_id=%s AND id=%s FOR UPDATE",
            (tenant_id, outbox_id),
        )
        outbox = cur.fetchone()
        if outbox is None:
            raise KeyError(outbox_id)
        if outbox["job_type"] == "aggregate_saga":
            raise ValueError("aggregate_saga cancellation requires its saga service")
        status = str(outbox["status"])
        if status == "cancelled":
            return CancelOutcome.CONFIRMED
        if status == "outcome_unknown":
            return CancelOutcome.UNKNOWN
        if status in {"dispatched", "dead_letter", "expired_unexecuted"}:
            return CancelOutcome.NOT_CANCELLABLE_ALREADY_EXECUTED
        if status == "leased":
            if outbox["dispatch_started_at"] is None:
                cur.execute(
                    "UPDATE outbox SET status='cancelled',"
                    "cancel_requested_at=COALESCE(cancel_requested_at,%s),"
                    "lease_owner=NULL,lease_expires_at=NULL,next_attempt_at=NULL "
                    "WHERE tenant_id=%s AND id=%s AND status='leased' "
                    "AND dispatch_started_at IS NULL",
                    (now, tenant_id, outbox_id),
                )
                if cur.rowcount != 1:
                    raise RuntimeError("outbox pre-dispatch cancellation lost its CAS race")
                cur.execute(
                    "UPDATE driver_calls SET status='cancelled_before_dispatch' "
                    "WHERE tenant_id=%s AND idempotency_key=%s",
                    (tenant_id, outbox["idempotency_key"]),
                )
                return CancelOutcome.CONFIRMED
            cur.execute(
                "UPDATE outbox SET cancel_requested_at=COALESCE(cancel_requested_at,%s) "
                "WHERE tenant_id=%s AND id=%s AND status='leased'",
                (now, tenant_id, outbox_id),
            )
            if cur.rowcount != 1:
                raise RuntimeError("outbox cancellation request lost its CAS race")
            return CancelOutcome.REQUESTED
        if status not in {"pending", "failed"}:
            raise RuntimeError(f"unsupported outbox status: {status}")
        cur.execute(
            "UPDATE outbox SET status='cancelled',"
            "cancel_requested_at=COALESCE(cancel_requested_at,%s),"
            "lease_owner=NULL,lease_expires_at=NULL,next_attempt_at=NULL "
            "WHERE tenant_id=%s AND id=%s AND status=%s",
            (now, tenant_id, outbox_id, status),
        )
        if cur.rowcount != 1:
            raise RuntimeError("outbox cancellation lost its CAS race")
        return CancelOutcome.CONFIRMED

    def dispatch(
        self,
        scope: Any,
        dispatcher: Dispatcher,
        *,
        include_failed: bool = False,
        worker_id: str = "outbox-worker",
        lease_seconds: int = 300,
    ) -> int:
        """Reconcile traces, then claim effects without ever replaying a terminal job."""
        trace_worker_id = f"{worker_id}:trace"
        if self._trace_hook is not None:
            # A failed-attempt trace must be closed before the same outbox row is
            # claimed for another provider attempt, otherwise its single durable
            # trace envelope could be overwritten by the next outcome.
            self.drain_traces(
                scope,
                worker_id=trace_worker_id,
                lease_seconds=lease_seconds,
            )
        jobs = self._claim_dispatch_jobs(
            scope,
            include_failed=include_failed,
            worker_id=worker_id,
            lease_seconds=lease_seconds,
        )
        dispatched = 0
        for job in jobs:
            dispatched += self._dispatch_claimed(job, dispatcher, scope)
        if self._aggregate_worker is not None:
            dispatched += int(
                self._aggregate_worker.dispatch(
                    scope,
                    worker_id=f"{worker_id}:aggregate",
                    lease_seconds=lease_seconds,
                )
            )
        if self._trace_hook is not None:
            # Best-effort in the current tick; hook failures stay durable and are
            # retried by the pre-dispatch reconciliation on the next tick.
            self.drain_traces(
                scope,
                worker_id=trace_worker_id,
                lease_seconds=lease_seconds,
            )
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
                    # Only a genuinely unknown outcome is quarantined: a row whose
                    # provider already returned carries result evidence and is
                    # finalized from it below (PLAN_40B §195 — absence of evidence
                    # is what forbids presuming success/retry).
                    "UPDATE outbox SET status='outcome_unknown',lease_owner=NULL,"
                    "lease_expires_at=NULL WHERE job_type<>'aggregate_saga' "
                    "AND status='leased' AND lease_expires_at<now() "
                    "AND dispatch_started_at IS NOT NULL "
                    "AND result_recorded_at IS NULL"
                )
                cur.execute(
                    "UPDATE outbox SET status='leased', attempts=attempts+1, "
                    "lease_owner=%s, lease_expires_at=now() + make_interval(secs => %s), "
                    "next_attempt_at=NULL "
                    "WHERE id IN ("
                    "  SELECT candidate.id FROM outbox candidate "
                    "  WHERE candidate.job_type <> 'aggregate_saga' "
                    # Recovery is not an admission decision.  The provider already
                    # returned, so every guard in the second branch -- all of which
                    # exist to stop an effect from *starting* -- has nothing left to
                    # prevent.  Applying them here would strand an executed effect in
                    # 'leased' forever, because the quarantine above deliberately no
                    # longer reclaims evidenced rows.  _dispatch_claimed never re-calls
                    # the provider for these; it only writes the audit and finalizes.
                    "    AND ((candidate.status='leased' "
                    "          AND candidate.lease_expires_at < now() "
                    "          AND candidate.result_recorded_at IS NOT NULL) "
                    "     OR ("
                    "       (candidate.status = ANY(%s) "
                    "        OR (candidate.status='leased' "
                    "            AND candidate.lease_expires_at < now() "
                    "            AND candidate.dispatch_started_at IS NULL)) "
                    "       AND (candidate.status<>'failed' "
                    "            OR candidate.dispatch_started_at IS NULL) "
                    "       AND candidate.cancel_requested_at IS NULL "
                    "       AND (candidate.execute_before IS NULL "
                    "            OR candidate.execute_before > now()) "
                    "       AND (candidate.next_attempt_at IS NULL "
                    "            OR candidate.next_attempt_at <= now()) "
                    "       AND (candidate.run_id IS NULL OR EXISTS ("
                    "         SELECT 1 FROM graph_runs owned_run "
                    "         WHERE owned_run.tenant_id=candidate.tenant_id "
                    "           AND owned_run.run_id=candidate.run_id "
                    "           AND owned_run.status='completed' "
                    "           AND owned_run.stop_requested_at IS NULL"
                    "       )) "
                    "       AND (%s::boolean = false OR "
                    "            candidate.trace_status IN ('not_required','emitted')) "
                    "       AND (candidate.approval_request_id IS NULL OR EXISTS ("
                    "         SELECT 1 FROM approval_requests approval "
                    "         JOIN graph_resumes resume ON resume.tenant_id = approval.tenant_id "
                    "           AND resume.approval_request_id = approval.id "
                    "         JOIN graph_runs run ON run.tenant_id = approval.tenant_id "
                    "           AND run.run_id = approval.run_id "
                    "         WHERE approval.tenant_id = candidate.tenant_id "
                    "           AND approval.id = candidate.approval_request_id "
                    "           AND approval.status = 'approved' "
                    "           AND resume.consumed_at IS NOT NULL "
                    "           AND run.status = 'completed'"
                    "       )) "
                    "     )) "
                    "  ORDER BY candidate.created_at FOR UPDATE SKIP LOCKED"
                    ") RETURNING *",
                    (worker_id, lease_seconds, statuses, self._trace_hook is not None),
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
        # Production's authorized dispatcher exposes the final-result hook.  Keeping
        # the hook injectable preserves the generic outbox contract for non-tool jobs
        # and makes crash-window tests deterministic.
        result_hook = self._tool_result_hook or getattr(dispatcher, "record_final_result", None)
        if job.get("result_recorded_at") is not None:
            # The provider already returned for this exact row; only the audit and/or
            # the terminal CAS were lost.  Finalize from that evidence -- replaying the
            # effect here would turn one approved action into two external effects.
            # record_final_result derives a deterministic audit id, so re-entering it
            # is an exact replay rather than a second result.
            recovered_ref = str(job["result_ref"])
            try:
                if result_hook is not None:
                    result_hook(job, "dispatched", recovered_ref, None)
            except PermanentDispatchError:
                # The effect happened, but its frozen authorization can no longer be
                # rebuilt, so the single authorize/result audit pair cannot be closed.
                # Never finalize an unaudited effect, and never spin on it either:
                # quarantine for operator reconcile/takeover, which is exactly where
                # this row went before evidence-based recovery existed.
                self._quarantine_outcome_unknown(job, scope)
                return 0
            return int(
                self._finalize_dispatch(job, scope, status="dispatched", raw_ref=recovered_ref)
            )
        if not self._confirm_dispatch(job, scope):
            return 0
        try:
            dispatch_claimed = getattr(dispatcher, "dispatch_claimed", None)
            raw_ref = (
                dispatch_claimed(job)
                if callable(dispatch_claimed)
                else _call_dispatcher(
                    dispatcher,
                    str(job["payload_ref"]),
                    str(job["idempotency_key"]),
                    str(scope.tenant_id),
                )
            )
        except PermanentDispatchError:
            if result_hook is not None:
                result_hook(
                    job,
                    "dead_letter",
                    None,
                    "permanent_dispatch_error",
                )
            # 🔒 신호는 **커밋 뒤**에만 낸다. `_finalize_dispatch` 가 False 면 CAS 를
            #    잃은 것이고, 그때 적재를 보고하면 존재하지 않는 DLQ 항목으로 이슈가 열린다.
            if self._finalize_dispatch(job, scope, status="dead_letter"):
                emit_outbox_dead_letter(
                    _log,
                    tenant_id=str(scope.tenant_id),
                    reason="permanent_dispatch_error",
                )
            return 0
        except DeferredDispatchError as exc:
            self._defer_dispatch(job, scope, retry_after=exc.retry_after)
            return 0
        except RetryableDispatchError:
            status = "dead_letter" if int(job["attempts"]) >= MAX_ATTEMPTS else "failed"
            # A transient attempt is not the final ToolResult.  Only the terminal
            # retry exhaustion closes the single authorize/result pair.
            if status == "dead_letter" and result_hook is not None:
                result_hook(
                    job,
                    status,
                    None,
                    "retry_exhausted",
                )
            finalized = self._finalize_dispatch(job, scope, status=status)
            # 🔒 커밋 뒤, 그리고 **최종 실패일 때만**. `failed` 는 재시도가 남아 있다는 뜻이라
            #    그것까지 신호로 내면 일시 오류마다 사람을 깨우게 된다.
            if finalized and status == "dead_letter":
                emit_outbox_dead_letter(
                    _log,
                    tenant_id=str(scope.tenant_id),
                    reason="retry_exhausted",
                )
            return 0
        # Record the outcome evidence first: from here on the effect is known to have
        # happened, so a crash must never let recovery presume "unknown" (and quarantine
        # a completed effect) nor replay the provider.  This must precede the audit and
        # the terminal CAS -- both of which can be lost to a crash.
        self._record_result_evidence(job, scope, raw_ref)
        if result_hook is not None:
            # Persist the immutable result audit before the outbox row becomes
            # terminal.  If the process crashes after this point, recovery finalizes
            # from the evidence above and the deterministic audit id makes
            # record_result an exact replay rather than a second result.
            result_hook(job, "dispatched", raw_ref, None)
        finalized = self._finalize_dispatch(job, scope, status="dispatched", raw_ref=raw_ref)
        return int(finalized)

    def _quarantine_outcome_unknown(self, job: dict[str, Any], scope: Any) -> None:
        """Park an executed-but-unauditable row where an operator must reconcile it.

        Bound to the claiming generation so a stale worker cannot terminalize a row
        that someone else already reclaimed.
        """

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE outbox SET status='outcome_unknown',lease_owner=NULL,"
                    "lease_expires_at=NULL WHERE tenant_id=%s AND id=%s "
                    "AND status='leased' AND lease_owner=%s AND attempts=%s",
                    (scope.tenant_id, job["id"], job["lease_owner"], job["attempts"]),
                )

    def _record_result_evidence(self, job: dict[str, Any], scope: Any, raw_ref: str) -> None:
        """Durably record that this row's provider call returned, before any audit/CAS.

        Bound to the claiming lease generation so a stale worker whose lease was already
        reclaimed cannot stamp evidence for someone else's attempt.  Losing this write
        is safe-by-omission: the row simply stays unknown and is quarantined instead of
        being finalized from evidence that was never durably recorded.
        """

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE outbox SET result_ref=%s, result_recorded_at=now() "
                    "WHERE tenant_id=%s AND id=%s AND status='leased' AND lease_owner=%s "
                    "AND attempts=%s AND result_recorded_at IS NULL",
                    (
                        raw_ref,
                        scope.tenant_id,
                        job["id"],
                        job["lease_owner"],
                        job["attempts"],
                    ),
                )

    def _confirm_dispatch(self, job: dict[str, Any], scope: Any) -> bool:
        """Persist the exact provider boundary after the final cancel/run recheck."""

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM outbox WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (scope.tenant_id, job["id"]),
                )
                current = cur.fetchone()
                if (
                    current is None
                    or current["status"] != "leased"
                    or current["lease_owner"] != job["lease_owner"]
                    or current["attempts"] != job["attempts"]
                    or current["dispatch_started_at"] is not None
                ):
                    return False
                if current["cancel_requested_at"] is not None:
                    cur.execute(
                        "UPDATE outbox SET status='cancelled',lease_owner=NULL,"
                        "lease_expires_at=NULL,next_attempt_at=NULL WHERE tenant_id=%s "
                        "AND id=%s AND status='leased' AND dispatch_started_at IS NULL",
                        (scope.tenant_id, job["id"]),
                    )
                    cur.execute(
                        "UPDATE driver_calls SET status='cancelled_before_dispatch' "
                        "WHERE tenant_id=%s AND idempotency_key=%s",
                        (scope.tenant_id, job["idempotency_key"]),
                    )
                    return False
                if current["run_id"] is not None:
                    cur.execute(
                        "SELECT status,stop_requested_at FROM graph_runs WHERE tenant_id=%s "
                        "AND run_id=%s FOR SHARE",
                        (scope.tenant_id, current["run_id"]),
                    )
                    run = cur.fetchone()
                    if (
                        run is None
                        or run["status"] != "completed"
                        or run["stop_requested_at"] is not None
                    ):
                        cur.execute(
                            "UPDATE outbox SET status='cancelled',cancel_requested_at=now(),"
                            "lease_owner=NULL,lease_expires_at=NULL,next_attempt_at=NULL "
                            "WHERE tenant_id=%s AND id=%s AND status='leased' "
                            "AND dispatch_started_at IS NULL",
                            (scope.tenant_id, job["id"]),
                        )
                        return False
                cur.execute(
                    "UPDATE outbox SET dispatch_started_at=clock_timestamp() "
                    "WHERE tenant_id=%s AND id=%s AND status='leased' AND lease_owner=%s "
                    "AND attempts=%s AND dispatch_started_at IS NULL "
                    "AND cancel_requested_at IS NULL",
                    (
                        scope.tenant_id,
                        job["id"],
                        job["lease_owner"],
                        job["attempts"],
                    ),
                )
                return cur.rowcount == 1

    def _defer_dispatch(
        self,
        job: dict[str, Any],
        scope: Any,
        *,
        retry_after: datetime,
    ) -> bool:
        """Release a wait-state lease without charging the effect attempt budget."""

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE outbox SET status='failed', attempts=attempts-1, "
                    "lease_owner=NULL, lease_expires_at=NULL, next_attempt_at=%s, "
                    "dispatch_started_at=NULL "
                    "WHERE id=%s AND status='leased' AND lease_owner=%s "
                    "AND attempts=%s AND attempts > 0",
                    (
                        retry_after,
                        job["id"],
                        job["lease_owner"],
                        job["attempts"],
                    ),
                )
                if cur.rowcount != 1:
                    return False
                cur.execute(
                    "UPDATE driver_calls SET raw_response_ref=NULL, normalized_ref=NULL, "
                    "status='deferred' WHERE tenant_id=%s AND idempotency_key=%s",
                    (scope.tenant_id, job["idempotency_key"]),
                )
                return True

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
                    "UPDATE outbox SET status=%s, lease_owner=NULL, lease_expires_at=NULL, "
                    "next_attempt_at=NULL, dispatch_started_at=CASE WHEN %s='failed' "
                    "THEN NULL ELSE dispatch_started_at END, "
                    "trace_status='pending', trace_attempts=0, trace_lease_owner=NULL, "
                    "trace_lease_expires_at=NULL, trace_last_error=NULL, trace_emitted_at=NULL "
                    "WHERE id=%s AND status='leased' AND lease_owner=%s AND attempts=%s",
                    (status, status, job["id"], job["lease_owner"], job["attempts"]),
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

    def drain_traces(
        self,
        scope: Any,
        *,
        worker_id: str = "outbox-trace-worker",
        lease_seconds: int = 300,
        limit: int = 100,
    ) -> int:
        """Publish pending terminal traces under a separate reclaimable lease.

        The hook only sees the already-finalized outbox/driver evidence.  It has no
        dispatcher reference, so reconciliation cannot repeat an external effect.
        """

        if self._trace_hook is None:
            return 0
        emitted = 0
        for job in self._claim_trace_jobs(
            scope,
            worker_id=worker_id,
            lease_seconds=lease_seconds,
            limit=limit,
        ):
            try:
                self._trace_hook(
                    job,
                    str(job["status"]),
                    str(job["trace_raw_ref"]) if job.get("trace_raw_ref") is not None else None,
                )
            except Exception as exc:
                self._mark_trace_failed(
                    job,
                    scope,
                    error_code=_trace_error_code(exc),
                )
                continue
            # Intentionally outside the hook exception handler.  A database/process
            # failure after successful publication leaves the row leased; stale-lease
            # reclaim safely replays deterministic ActiveRuntimeTracer span ids.
            emitted += int(self._mark_trace_emitted(job, scope))
        return emitted

    def _claim_trace_jobs(
        self,
        scope: Any,
        *,
        worker_id: str,
        lease_seconds: int,
        limit: int,
    ) -> list[dict[str, Any]]:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "WITH candidates AS ("
                    "  SELECT candidate.id FROM outbox candidate "
                    "  WHERE candidate.trace_status IN ('pending','failed') "
                    "     OR (candidate.trace_status='leased' "
                    "         AND candidate.trace_lease_expires_at < now()) "
                    "  ORDER BY candidate.created_at "
                    "  FOR UPDATE SKIP LOCKED LIMIT %s"
                    "), claimed AS ("
                    "  UPDATE outbox o SET trace_status='leased', "
                    "    trace_attempts=o.trace_attempts+1, trace_lease_owner=%s, "
                    "    trace_lease_expires_at=now()+make_interval(secs => %s), "
                    "    trace_last_error=NULL, trace_emitted_at=NULL "
                    "  FROM candidates WHERE o.id=candidates.id RETURNING o.*"
                    ") SELECT claimed.*, calls.raw_response_ref AS trace_raw_ref "
                    "FROM claimed LEFT JOIN driver_calls calls "
                    "  ON calls.tenant_id=claimed.tenant_id "
                    " AND calls.idempotency_key=claimed.idempotency_key "
                    "ORDER BY claimed.created_at",
                    (limit, worker_id, lease_seconds),
                )
                return [dict(row) for row in cur.fetchall()]

    def _mark_trace_emitted(self, job: dict[str, Any], scope: Any) -> bool:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE outbox SET trace_status='emitted', trace_lease_owner=NULL, "
                    "trace_lease_expires_at=NULL, trace_last_error=NULL, "
                    "trace_emitted_at=clock_timestamp() "
                    "WHERE id=%s AND trace_status='leased' AND trace_lease_owner=%s "
                    "AND trace_attempts=%s",
                    (job["id"], job["trace_lease_owner"], job["trace_attempts"]),
                )
                return cur.rowcount == 1

    def _mark_trace_failed(
        self,
        job: dict[str, Any],
        scope: Any,
        *,
        error_code: str,
    ) -> bool:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE outbox SET trace_status='failed', trace_lease_owner=NULL, "
                    "trace_lease_expires_at=NULL, trace_last_error=%s, "
                    "trace_emitted_at=NULL "
                    "WHERE id=%s AND trace_status='leased' AND trace_lease_owner=%s "
                    "AND trace_attempts=%s",
                    (
                        error_code[:120],
                        job["id"],
                        job["trace_lease_owner"],
                        job["trace_attempts"],
                    ),
                )
                return cur.rowcount == 1

    def status_of(self, outbox_id: str, scope: Any) -> str:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute("SELECT status FROM outbox WHERE id=%s", (outbox_id,))
                row = cur.fetchone()
                assert row is not None
                return str(row[0])
