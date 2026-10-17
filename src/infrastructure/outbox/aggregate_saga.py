"""Durable coordinator for approval-bound aggregate outbox actions."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.value_objects.manager import CancelOutcome
from src.infrastructure.observability.failure_signals import emit_outbox_dead_letter

_log = logging.getLogger(__name__)

ConnFactory = Callable[[], Connection]
AuthorizationGuard = Callable[[dict[str, Any]], None]


class AggregateSagaConflict(RuntimeError):
    """The caller lost a lease, cancellation, expiry, or terminal-state race."""


@dataclass(frozen=True)
class ClaimedApprovedActionStep:
    tenant_id: str
    approval_request_id: str
    aggregate_outbox_id: str
    step_id: str
    step_index: int
    step_kind: str
    tool_name: str
    tool_schema_hash: str
    risk_tier: str
    target_ref: str
    payload_ref: str
    payload_hash: str
    idempotency_key: str
    compensation_ref: str | None
    execute_before: datetime
    attempt_count: int
    lease_owner: str
    lease_expires_at: datetime


def _effective_now(value: datetime | None) -> datetime:
    now = value or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return now.astimezone(UTC)


class PostgresAggregateSagaService:
    """Claim, cancel, expire, and roll up immutable approved child effects.

    A caller must invoke :meth:`confirm_dispatch` with the current safety-policy
    guard immediately before a handler crosses the external-effect boundary.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def claim_next(
        self,
        scope: Any,
        *,
        worker_id: str,
        lease_seconds: int = 300,
        now: datetime | None = None,
    ) -> ClaimedApprovedActionStep | None:
        claimed, dead_lettered = self._claim_next_committed(
            scope,
            worker_id=worker_id,
            lease_seconds=lease_seconds,
            now=now,
        )
        # 🔒 여기는 트랜잭션 **밖**이다. 안에서 내면 롤백된 적재를 보고하게 된다.
        if dead_lettered:
            emit_outbox_dead_letter(
                _log,
                tenant_id=str(scope.tenant_id),
                reason="aggregate_steps_exhausted",
            )
        return claimed

    def _claim_next_committed(
        self,
        scope: Any,
        *,
        worker_id: str,
        lease_seconds: int,
        now: datetime | None,
    ) -> tuple[ClaimedApprovedActionStep | None, bool]:
        """claim_next 의 본문. 두 번째 값은 **최종 실패로 정리됐는지**다.

        ⚠️ 이 안에서 로그를 내지 않는다. 트랜잭션이 아직 커밋되지 않았다.
        """
        if not worker_id.strip():
            raise ValueError("worker_id must be non-empty")
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be between 1 and 3600")
        effective_now = _effective_now(now)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # Explicit start times are compared to the database clock, never
                # an injected/fast worker clock. Legacy NULL schedules are unchanged.
                cur.execute("SELECT clock_timestamp() AS now")
                clock_row = cur.fetchone()
                if clock_row is None:
                    raise AggregateSagaConflict("database clock is unavailable")
                db_now = clock_row["now"]
                cur.execute(
                    "SELECT outbox.* FROM outbox "
                    "JOIN approval_requests approval ON approval.tenant_id=outbox.tenant_id "
                    "AND approval.id=outbox.approval_request_id "
                    "JOIN graph_runs run ON run.tenant_id=approval.tenant_id "
                    "AND run.run_id=approval.run_id "
                    "WHERE outbox.job_type='aggregate_saga' "
                    "AND (outbox.status IN ('pending','failed') OR "
                    "(outbox.status='leased' AND outbox.lease_expires_at <= %s)) "
                    "AND approval.status='approved' AND run.status='completed' "
                    "AND run.stop_requested_at IS NULL "
                    # A resumed graph proves the decision for runs that parked for approval. A
                    # native staff contact has no resume: its human decision is a grant row.
                    "AND (EXISTS (SELECT 1 FROM graph_resumes resume "
                    "WHERE resume.tenant_id=approval.tenant_id "
                    "AND resume.approval_request_id=approval.id "
                    "AND resume.consumed_at IS NOT NULL) "
                    "OR EXISTS (SELECT 1 FROM manager_staff_contact_grants staff_grant "
                    "WHERE staff_grant.tenant_id=approval.tenant_id "
                    "AND staff_grant.approval_request_id=approval.id)) "
                    # Future approved work must not starve a later ready envelope.
                    "AND (outbox.status='leased' OR outbox.cancel_requested_at IS NOT NULL "
                    "OR outbox.execute_before <= %s "
                    "OR NOT EXISTS (SELECT 1 FROM approved_action_steps future "
                    "WHERE future.tenant_id=outbox.tenant_id "
                    "AND future.aggregate_outbox_id=outbox.id "
                    "AND future.status IN ('pending','failed') "
                    "AND future.not_before IS NOT NULL) "
                    "OR EXISTS (SELECT 1 FROM approved_action_steps terminal "
                    "WHERE terminal.tenant_id=outbox.tenant_id "
                    "AND terminal.aggregate_outbox_id=outbox.id "
                    "AND (terminal.status='outcome_unknown' OR "
                    "(terminal.status='failed' AND "
                    "terminal.attempt_count>=terminal.max_attempts))) "
                    "OR EXISTS (SELECT 1 FROM approved_action_steps ready "
                    "WHERE ready.tenant_id=outbox.tenant_id "
                    "AND ready.aggregate_outbox_id=outbox.id "
                    "AND (ready.status='pending' OR "
                    "(ready.status='failed' AND ready.attempt_count<ready.max_attempts)) "
                    "AND (ready.not_before IS NULL OR ready.not_before<=%s) "
                    "AND ready.execute_before>%s AND ready.cancel_requested_at IS NULL "
                    "AND (ready.tool_name<>'manager_staff_contact' "
                    "OR NOT app.staff_contact_quiet(app.staff_contact_dispatch_now())) "
                    "AND NOT EXISTS (SELECT 1 FROM unnest(ready.precondition_step_ids) needed(id) "
                    "LEFT JOIN approved_action_steps prior ON prior.tenant_id=ready.tenant_id "
                    "AND prior.aggregate_outbox_id=ready.aggregate_outbox_id "
                    "AND prior.step_id=needed.id "
                    "WHERE prior.status IS DISTINCT FROM 'completed'))) "
                    "ORDER BY outbox.created_at FOR UPDATE OF outbox SKIP LOCKED LIMIT 1",
                    (effective_now, effective_now, db_now, effective_now),
                )
                outbox = cur.fetchone()
                if outbox is None:
                    return None, False
                if outbox["cancel_requested_at"] is not None:
                    self._cancel_unstarted(cur, outbox, effective_now)
                    return None, False
                if outbox["execute_before"] <= effective_now:
                    self._terminalize_expired(cur, outbox, effective_now)
                    return None, False
                if outbox["status"] == "leased":
                    if self._reconcile_stale_lease(cur, outbox, effective_now):
                        return None, False

                cur.execute(
                    "SELECT step.* FROM approved_action_steps step "
                    "WHERE step.tenant_id=%s AND step.aggregate_outbox_id=%s "
                    "AND (step.status='pending' OR "
                    "(step.status='failed' AND step.attempt_count < step.max_attempts)) "
                    "AND step.execute_before > %s AND step.cancel_requested_at IS NULL "
                    "AND (step.not_before IS NULL OR step.not_before<=%s) "
                    "AND (step.tool_name<>'manager_staff_contact' "
                    "OR NOT app.staff_contact_quiet(app.staff_contact_dispatch_now())) "
                    "AND NOT EXISTS (SELECT 1 FROM unnest(step.precondition_step_ids) required(id) "
                    "LEFT JOIN approved_action_steps prior ON prior.tenant_id=step.tenant_id "
                    "AND prior.aggregate_outbox_id=step.aggregate_outbox_id "
                    "AND prior.step_id=required.id WHERE prior.status "
                    "IS DISTINCT FROM 'completed') "
                    "ORDER BY step.step_index FOR UPDATE OF step SKIP LOCKED LIMIT 1",
                    (scope.tenant_id, outbox["id"], effective_now, db_now),
                )
                step = cur.fetchone()
                if step is None:
                    return None, self._roll_up_without_claim(cur, outbox, effective_now)
                cur.execute(
                    "UPDATE outbox SET status='leased',attempts=attempts+1,lease_owner=%s,"
                    "lease_expires_at=%s+make_interval(secs=>%s) "
                    "WHERE tenant_id=%s AND id=%s AND status IN ('pending','failed') "
                    "RETURNING lease_expires_at",
                    (worker_id, effective_now, lease_seconds, scope.tenant_id, outbox["id"]),
                )
                lease = cur.fetchone()
                if lease is None:
                    raise AggregateSagaConflict("aggregate outbox claim lost its CAS race")
                cur.execute(
                    "UPDATE approved_action_steps SET status='leased',"
                    "attempt_count=attempt_count+1,lease_owner=%s,lease_expires_at=%s "
                    "WHERE tenant_id=%s AND step_id=%s AND status IN ('pending','failed') "
                    "AND attempt_count < max_attempts RETURNING *",
                    (
                        worker_id,
                        lease["lease_expires_at"],
                        scope.tenant_id,
                        step["step_id"],
                    ),
                )
                claimed = cur.fetchone()
                if claimed is None:
                    raise AggregateSagaConflict("aggregate step claim lost its CAS race")
                return self._claim_dto(claimed), False

    def confirm_dispatch(
        self,
        claim: ClaimedApprovedActionStep,
        scope: Any,
        *,
        authorization_guard: AuthorizationGuard,
        now: datetime | None = None,
    ) -> bool:
        """Let cancellation/expiry win or mark the exact leased generation as started."""

        effective_now = _effective_now(now)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                lock_prefix = getattr(authorization_guard, "lock_prefix_in_transaction", None)
                if callable(lock_prefix):
                    lock_prefix(cur)
                outbox, step = self._lock_claim(cur, claim, scope)
                if (
                    outbox["cancel_requested_at"] is not None
                    or step["cancel_requested_at"] is not None
                ):
                    self._cancel_unstarted(cur, outbox, effective_now)
                    return False
                if (
                    outbox["execute_before"] <= effective_now
                    or step["execute_before"] <= effective_now
                ):
                    self._terminalize_expired(cur, outbox, effective_now)
                    return False
                if step["not_before"] is not None:
                    cur.execute("SELECT clock_timestamp() AS now")
                    clock_row = cur.fetchone()
                    if clock_row is None:
                        raise AggregateSagaConflict("database clock is unavailable")
                    if step["not_before"] > clock_row["now"]:
                        raise AggregateSagaConflict("approved action start is not due")
                authorize_in_transaction = getattr(
                    authorization_guard,
                    "authorize_in_transaction",
                    None,
                )
                # The guard's contract is step_row["step_id"] == claim.step_id, and
                # the canonical step_id is a str (ClaimedApprovedActionStep.step_id).
                # psycopg yields a UUID for the uuid column, so normalize before the
                # guard sees it — never leak the raw DB representation.
                guard_row = {**dict(step), "step_id": str(step["step_id"])}
                if callable(authorize_in_transaction):
                    authorize_in_transaction(cur, guard_row)
                else:
                    authorization_guard(guard_row)
                cur.execute(
                    "UPDATE approved_action_steps SET started_at=%s "
                    "WHERE tenant_id=%s AND step_id=%s AND status='leased' "
                    "AND lease_owner=%s AND attempt_count=%s AND started_at IS NULL",
                    (
                        effective_now,
                        scope.tenant_id,
                        claim.step_id,
                        claim.lease_owner,
                        claim.attempt_count,
                    ),
                )
                if cur.rowcount != 1:
                    raise AggregateSagaConflict("aggregate step already started or lease lost")
                return True

    def finish_step(
        self,
        claim: ClaimedApprovedActionStep,
        scope: Any,
        *,
        outcome: Literal["completed", "failed", "outcome_unknown"],
        receipt_ref: str | None,
        retryable: bool = False,
        now: datetime | None = None,
    ) -> None:
        effective_now = _effective_now(now)
        if outcome == "completed" and not receipt_ref:
            raise ValueError("completed aggregate step requires receipt_ref")
        dead_lettered = False
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                outbox, step = self._lock_claim(cur, claim, scope)
                if step["started_at"] is None:
                    raise AggregateSagaConflict("aggregate effect was not confirmed before finish")
                finished_at = effective_now if outcome != "failed" else None
                cur.execute(
                    "UPDATE approved_action_steps SET status=%s,receipt_ref=%s,finished_at=%s,"
                    "started_at=CASE WHEN %s='failed' THEN NULL ELSE started_at END,"
                    "lease_owner=NULL,lease_expires_at=NULL WHERE tenant_id=%s AND step_id=%s "
                    "AND status='leased' AND lease_owner=%s AND attempt_count=%s",
                    (
                        outcome,
                        receipt_ref,
                        finished_at,
                        outcome,
                        scope.tenant_id,
                        claim.step_id,
                        claim.lease_owner,
                        claim.attempt_count,
                    ),
                )
                if cur.rowcount != 1:
                    raise AggregateSagaConflict("aggregate step finish lost its CAS race")
                if outcome == "outcome_unknown":
                    self._cancel_remaining(cur, outbox, effective_now)
                    self._finish_outbox(cur, outbox, "outcome_unknown")
                elif outcome == "failed" and (
                    not retryable or int(step["attempt_count"]) >= int(step["max_attempts"])
                ):
                    self._cancel_remaining(
                        cur,
                        outbox,
                        effective_now,
                        exclude_step_id=claim.step_id,
                    )
                    dead_lettered = self._finish_outbox(cur, outbox, "dead_letter")
                elif outcome == "failed":
                    self._release_outbox(cur, outbox)
                else:
                    cur.execute(
                        "SELECT bool_and(status='completed') AS done FROM approved_action_steps "
                        "WHERE tenant_id=%s AND aggregate_outbox_id=%s",
                        (scope.tenant_id, outbox["id"]),
                    )
                    done_row = cur.fetchone()
                    assert done_row is not None
                    done = bool(done_row["done"])
                    if done:
                        self._finish_outbox(cur, outbox, "dispatched")
                    else:
                        self._release_outbox(cur, outbox)
        # 🔒 트랜잭션 밖. 예외로 롤백되면 여기 도달하지 않는다.
        if dead_lettered:
            emit_outbox_dead_letter(
                _log,
                tenant_id=str(scope.tenant_id),
                reason="aggregate_step_retry_exhausted",
            )

    def reject_unstarted(
        self,
        claim: ClaimedApprovedActionStep,
        scope: Any,
        *,
        retryable: bool,
        now: datetime | None = None,
    ) -> None:
        """Fail closed before the external-effect boundary.

        Registry and current-authorization denials are permanent.  A transient
        authorization-store failure may release the exact unstarted generation
        for a later tick, but it can never turn into a started effect.
        """

        effective_now = _effective_now(now)
        dead_lettered = False
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                outbox, step = self._lock_claim(cur, claim, scope)
                if step["started_at"] is not None:
                    raise AggregateSagaConflict(
                        "started aggregate effect cannot use unstarted rejection"
                    )
                cur.execute(
                    "UPDATE approved_action_steps SET status='failed',started_at=NULL,"
                    "lease_owner=NULL,lease_expires_at=NULL WHERE tenant_id=%s "
                    "AND step_id=%s AND status='leased' AND lease_owner=%s "
                    "AND attempt_count=%s AND started_at IS NULL",
                    (
                        scope.tenant_id,
                        claim.step_id,
                        claim.lease_owner,
                        claim.attempt_count,
                    ),
                )
                if cur.rowcount != 1:
                    raise AggregateSagaConflict("aggregate unstarted rejection lost its CAS race")
                if retryable and int(step["attempt_count"]) < int(step["max_attempts"]):
                    self._release_outbox(cur, outbox)
                    return
                self._cancel_remaining(
                    cur,
                    outbox,
                    effective_now,
                    exclude_step_id=claim.step_id,
                )
                dead_lettered = self._finish_outbox(cur, outbox, "dead_letter")
        # 🔒 트랜잭션 밖. 재시도가 남아 있어 조기 반환한 경로는 여기 오지 않는다.
        if dead_lettered:
            emit_outbox_dead_letter(
                _log,
                tenant_id=str(scope.tenant_id),
                reason="aggregate_step_rejected_unstarted",
            )

    def defer_unstarted(
        self,
        claim: ClaimedApprovedActionStep,
        scope: Any,
    ) -> None:
        """Hold an unstarted staff contact for quiet hours (PLAN_70 decision 7).

        The reviewed `not_before` is immutable and stays as approved. The lease is returned and
        the attempt the claim spent is given back, so the single approved send is still
        available at 08:00 KST. An effect that already started can never be deferred.
        """

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                outbox, step = self._lock_claim(cur, claim, scope)
                if step["started_at"] is not None or step["tool_name"] != "manager_staff_contact":
                    raise AggregateSagaConflict("only an unstarted staff contact can be held")
                cur.execute(
                    "INSERT INTO manager_staff_contact_deferrals(tenant_id,id,store_id,"
                    "approval_request_id,step_id,reviewed_not_before,execute_before) "
                    "SELECT %s,gen_random_uuid(),a.store_id,a.id,%s,%s,%s FROM approval_requests a "
                    "WHERE a.tenant_id=%s AND a.id=%s ON CONFLICT (tenant_id,step_id,release_at) "
                    "DO NOTHING",
                    (
                        scope.tenant_id,
                        claim.step_id,
                        step["not_before"],
                        step["execute_before"],
                        scope.tenant_id,
                        claim.approval_request_id,
                    ),
                )
                cur.execute(
                    "UPDATE approved_action_steps SET status='failed',lease_owner=NULL,"
                    "lease_expires_at=NULL,attempt_count=attempt_count-1 WHERE tenant_id=%s "
                    "AND step_id=%s AND status='leased' AND lease_owner=%s AND attempt_count=%s "
                    "AND started_at IS NULL AND attempt_count>0",
                    (scope.tenant_id, claim.step_id, claim.lease_owner, claim.attempt_count),
                )
                if cur.rowcount != 1:
                    raise AggregateSagaConflict("staff contact hold lost its CAS race")
                cur.execute(
                    "UPDATE outbox SET attempts=GREATEST(attempts-1,0) "
                    "WHERE tenant_id=%s AND id=%s",
                    (scope.tenant_id, outbox["id"]),
                )
                self._release_outbox(cur, outbox)

    def request_cancel(
        self,
        approval_request_id: str,
        scope: Any,
        *,
        now: datetime | None = None,
    ) -> CancelOutcome:
        effective_now = _effective_now(now)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM outbox WHERE tenant_id=%s AND approval_request_id=%s "
                    "AND job_type='aggregate_saga' FOR UPDATE",
                    (scope.tenant_id, approval_request_id),
                )
                outbox = cur.fetchone()
                if outbox is None:
                    raise KeyError(approval_request_id)
                return self._request_cancel_locked(cur, outbox, effective_now)

    def request_cancel_outbox_in_transaction(
        self,
        cur: Any,
        *,
        tenant_id: str,
        outbox_id: str,
        now: datetime,
    ) -> CancelOutcome:
        """Cancel an aggregate envelope without opening a nested transaction."""

        cur.execute(
            "SELECT * FROM outbox WHERE tenant_id=%s AND id=%s "
            "AND job_type='aggregate_saga' FOR UPDATE",
            (tenant_id, outbox_id),
        )
        outbox = cur.fetchone()
        if outbox is None:
            raise KeyError(outbox_id)
        return self._request_cancel_locked(cur, outbox, now)

    @staticmethod
    def _request_cancel_locked(cur: Any, outbox: Any, now: datetime) -> CancelOutcome:
        status = str(outbox["status"])
        if status == "cancelled":
            return CancelOutcome.CONFIRMED
        if status == "outcome_unknown":
            return CancelOutcome.UNKNOWN
        if status in {"dispatched", "dead_letter", "expired_unexecuted"}:
            return CancelOutcome.NOT_CANCELLABLE_ALREADY_EXECUTED
        cur.execute(
            "UPDATE outbox SET cancel_requested_at=COALESCE(cancel_requested_at,%s) "
            "WHERE tenant_id=%s AND id=%s",
            (now, outbox["tenant_id"], outbox["id"]),
        )
        cur.execute(
            "SELECT count(*) FILTER (WHERE status='leased' AND started_at IS NOT NULL) "
            "AS started FROM approved_action_steps WHERE tenant_id=%s "
            "AND aggregate_outbox_id=%s",
            (outbox["tenant_id"], outbox["id"]),
        )
        started_row = cur.fetchone()
        assert started_row is not None
        if int(started_row["started"]):
            cur.execute(
                "UPDATE approved_action_steps SET cancel_requested_at=%s "
                "WHERE tenant_id=%s AND aggregate_outbox_id=%s AND status='leased'",
                (now, outbox["tenant_id"], outbox["id"]),
            )
            return CancelOutcome.REQUESTED
        PostgresAggregateSagaService._cancel_unstarted(cur, outbox, now)
        return CancelOutcome.CONFIRMED

    def expire_due(
        self,
        scope: Any,
        *,
        now: datetime | None = None,
        limit: int = 100,
    ) -> int:
        effective_now = _effective_now(now)
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM outbox WHERE tenant_id=%s AND job_type='aggregate_saga' "
                    "AND status IN ('pending','failed','leased') AND execute_before <= %s "
                    "ORDER BY execute_before,id FOR UPDATE SKIP LOCKED LIMIT %s",
                    (scope.tenant_id, effective_now, limit),
                )
                rows = list(cur.fetchall())
                for outbox in rows:
                    self._terminalize_expired(cur, outbox, effective_now)
                return len(rows)

    @staticmethod
    def _lock_claim(cur: Any, claim: ClaimedApprovedActionStep, scope: Any) -> tuple[Any, Any]:
        cur.execute(
            "SELECT * FROM outbox WHERE tenant_id=%s AND id=%s FOR UPDATE",
            (scope.tenant_id, claim.aggregate_outbox_id),
        )
        outbox = cur.fetchone()
        if (
            outbox is None
            or outbox["status"] != "leased"
            or outbox["lease_owner"] != claim.lease_owner
        ):
            raise AggregateSagaConflict("aggregate outbox lease lost")
        cur.execute(
            "SELECT * FROM approved_action_steps WHERE tenant_id=%s AND step_id=%s FOR UPDATE",
            (scope.tenant_id, claim.step_id),
        )
        step = cur.fetchone()
        if (
            step is None
            or step["status"] != "leased"
            or step["lease_owner"] != claim.lease_owner
            or int(step["attempt_count"]) != claim.attempt_count
        ):
            raise AggregateSagaConflict("aggregate step lease lost")
        return outbox, step

    @staticmethod
    def _reconcile_stale_lease(cur: Any, outbox: Any, now: datetime) -> bool:
        cur.execute(
            "SELECT * FROM approved_action_steps WHERE tenant_id=%s "
            "AND aggregate_outbox_id=%s AND status='leased' FOR UPDATE",
            (outbox["tenant_id"], outbox["id"]),
        )
        stale = cur.fetchone()
        if stale is not None and stale["started_at"] is not None:
            cur.execute(
                "UPDATE approved_action_steps SET status='outcome_unknown',finished_at=%s,"
                "lease_owner=NULL,lease_expires_at=NULL WHERE tenant_id=%s AND step_id=%s",
                (now, outbox["tenant_id"], stale["step_id"]),
            )
            PostgresAggregateSagaService._cancel_remaining(cur, outbox, now)
            PostgresAggregateSagaService._finish_outbox(cur, outbox, "outcome_unknown")
            return True
        if stale is not None:
            cur.execute(
                "UPDATE approved_action_steps SET status='failed',lease_owner=NULL,"
                "lease_expires_at=NULL WHERE tenant_id=%s AND step_id=%s",
                (outbox["tenant_id"], stale["step_id"]),
            )
        PostgresAggregateSagaService._release_outbox(cur, outbox)
        return False

    @staticmethod
    def _roll_up_without_claim(cur: Any, outbox: Any, now: datetime) -> bool:
        """claim 없이 집계 상태를 정리하고, 최종 실패로 끝났는지 돌려준다."""
        cur.execute(
            "SELECT count(*) FILTER (WHERE status='completed') AS completed,"
            "count(*) FILTER (WHERE status IN ('pending','failed','leased')) AS active,"
            "count(*) FILTER (WHERE status='failed' AND attempt_count >= max_attempts) "
            "AS exhausted,"
            "count(*) FILTER (WHERE status='outcome_unknown') AS unknown "
            "FROM approved_action_steps WHERE tenant_id=%s AND aggregate_outbox_id=%s",
            (outbox["tenant_id"], outbox["id"]),
        )
        counts = cur.fetchone()
        if int(counts["unknown"]):
            PostgresAggregateSagaService._finish_outbox(cur, outbox, "outcome_unknown")
        elif int(counts["exhausted"]):
            PostgresAggregateSagaService._cancel_remaining(cur, outbox, now)
            return PostgresAggregateSagaService._finish_outbox(cur, outbox, "dead_letter")
        elif not int(counts["active"]):
            status = "dispatched" if int(counts["completed"]) else "dead_letter"
            return PostgresAggregateSagaService._finish_outbox(cur, outbox, status)
        elif outbox["execute_before"] <= now:
            PostgresAggregateSagaService._terminalize_expired(cur, outbox, now)
        else:
            PostgresAggregateSagaService._release_outbox(cur, outbox)
        return False

    @staticmethod
    def _terminalize_expired(cur: Any, outbox: Any, now: datetime) -> None:
        cur.execute(
            "SELECT count(*) FILTER (WHERE status='completed') AS completed,"
            "count(*) FILTER (WHERE status='leased' AND started_at IS NOT NULL) AS started "
            "FROM approved_action_steps WHERE tenant_id=%s AND aggregate_outbox_id=%s",
            (outbox["tenant_id"], outbox["id"]),
        )
        counts = cur.fetchone()
        uncertain = bool(int(counts["completed"]) or int(counts["started"]))
        cur.execute(
            "UPDATE approved_action_steps SET status=CASE "
            "WHEN status='leased' AND started_at IS NOT NULL THEN 'outcome_unknown' "
            "ELSE 'cancelled' END,finished_at=%s,lease_owner=NULL,lease_expires_at=NULL "
            "WHERE tenant_id=%s AND aggregate_outbox_id=%s "
            "AND status IN ('pending','failed','leased')",
            (now, outbox["tenant_id"], outbox["id"]),
        )
        PostgresAggregateSagaService._finish_outbox(
            cur,
            outbox,
            "outcome_unknown" if uncertain else "expired_unexecuted",
        )

    @staticmethod
    def _cancel_unstarted(cur: Any, outbox: Any, now: datetime) -> None:
        cur.execute(
            "SELECT count(*) FILTER (WHERE status='leased' AND started_at IS NOT NULL) "
            "AS started FROM approved_action_steps WHERE tenant_id=%s "
            "AND aggregate_outbox_id=%s",
            (outbox["tenant_id"], outbox["id"]),
        )
        if int(cur.fetchone()["started"]):
            cur.execute(
                "UPDATE approved_action_steps SET status='outcome_unknown',finished_at=%s,"
                "lease_owner=NULL,lease_expires_at=NULL WHERE tenant_id=%s "
                "AND aggregate_outbox_id=%s AND status='leased' AND started_at IS NOT NULL",
                (now, outbox["tenant_id"], outbox["id"]),
            )
            PostgresAggregateSagaService._cancel_remaining(cur, outbox, now)
            PostgresAggregateSagaService._finish_outbox(cur, outbox, "outcome_unknown")
            return
        cur.execute(
            "UPDATE approved_action_steps SET status='cancelled',finished_at=%s,"
            "lease_owner=NULL,lease_expires_at=NULL,cancel_requested_at=COALESCE("
            "cancel_requested_at,%s) WHERE tenant_id=%s AND aggregate_outbox_id=%s "
            "AND (status IN ('pending','failed') OR "
            "(status='leased' AND started_at IS NULL))",
            (now, now, outbox["tenant_id"], outbox["id"]),
        )
        PostgresAggregateSagaService._finish_outbox(cur, outbox, "cancelled")

    @staticmethod
    def _cancel_remaining(
        cur: Any,
        outbox: Any,
        now: datetime,
        *,
        exclude_step_id: str | None = None,
    ) -> None:
        cur.execute(
            "UPDATE approved_action_steps SET status='cancelled',finished_at=%s,"
            "lease_owner=NULL,lease_expires_at=NULL WHERE tenant_id=%s "
            "AND aggregate_outbox_id=%s AND status IN ('pending','failed') "
            "AND (%s::uuid IS NULL OR step_id<>%s::uuid)",
            (
                now,
                outbox["tenant_id"],
                outbox["id"],
                exclude_step_id,
                exclude_step_id,
            ),
        )

    @staticmethod
    def _finish_outbox(cur: Any, outbox: Any, status: str) -> bool:
        """outbox 를 종료 상태로 넘기고, 그것이 **최종 실패였는지** 돌려준다.

        🔒 반환값은 신호를 낼지 정하는 데만 쓴다. 여기서 직접 로그를 내지 않는 이유는
        이 메서드가 **트랜잭션 안**이기 때문이다. 롤백되면 존재하지 않는 DLQ 적재를
        보고하게 된다([[true-return-value-is-not-delivery]]).
        """
        cur.execute(
            "UPDATE outbox SET status=%s,lease_owner=NULL,lease_expires_at=NULL,"
            "next_attempt_at=NULL,trace_status=CASE WHEN trace_status='not_required' "
            "THEN 'pending' ELSE trace_status END WHERE tenant_id=%s AND id=%s",
            (status, outbox["tenant_id"], outbox["id"]),
        )
        return status == "dead_letter"

    @staticmethod
    def _release_outbox(cur: Any, outbox: Any) -> None:
        cur.execute(
            "UPDATE outbox SET status='pending',lease_owner=NULL,lease_expires_at=NULL "
            "WHERE tenant_id=%s AND id=%s AND status='leased'",
            (outbox["tenant_id"], outbox["id"]),
        )

    @staticmethod
    def _claim_dto(row: Any) -> ClaimedApprovedActionStep:
        return ClaimedApprovedActionStep(
            tenant_id=str(row["tenant_id"]),
            approval_request_id=str(row["approval_request_id"]),
            aggregate_outbox_id=str(row["aggregate_outbox_id"]),
            step_id=str(row["step_id"]),
            step_index=int(row["step_index"]),
            step_kind=str(row["step_kind"]),
            tool_name=str(row["tool_name"]),
            tool_schema_hash=str(row["tool_schema_hash"]),
            risk_tier=str(row["risk_tier"]),
            target_ref=str(row["target_ref"]),
            payload_ref=str(row["payload_ref"]),
            payload_hash=str(row["payload_hash"]),
            idempotency_key=str(row["idempotency_key"]),
            compensation_ref=(
                str(row["compensation_ref"]) if row["compensation_ref"] is not None else None
            ),
            execute_before=row["execute_before"],
            attempt_count=int(row["attempt_count"]),
            lease_owner=str(row["lease_owner"]),
            lease_expires_at=row["lease_expires_at"],
        )
