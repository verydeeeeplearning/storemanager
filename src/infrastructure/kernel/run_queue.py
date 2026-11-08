"""DB-as-queue RunQueue — graph_runs lease 기반 claim (PLAN_34 §3.3 · IMPL_TRAJECTORY A1).

Redis/SQS 없이 Postgres만으로 자율 루프 큐를 구현한다(D34-3). `lease_owner`/`lease_expires_at`로
가시성 타임아웃을, `FOR UPDATE SKIP LOCKED`로 동시 워커 이중 claim 0을 보장한다. claim 대상은
비-terminal이며 사람 게이트(waiting_approval)·종료중(cancelling)이 아닌 run이다. TenantScope로
RLS를 강제(테넌트 워커) — 전역 워커는 service-role 경로로 주입한다(composition).
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import asdict, dataclass, replace
from math import isfinite
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.interfaces.ports import FailureEnvelope, RetryPolicy, TerminationReason
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.domain.value_objects.run_state import TERMINAL_STATES, RunStatus

ConnFactory = Callable[[], Connection]

# tick이 claim 가능한 status — 비terminal ∧ 사람 게이트(승인 대기)·종료중 제외.
_NON_CLAIMABLE = TERMINAL_STATES | {RunStatus.WAITING_APPROVAL, RunStatus.CANCELLING}
CLAIMABLE_STATES: tuple[str, ...] = tuple(s.value for s in RunStatus if s not in _NON_CLAIMABLE)

# 종료 reason → terminal status (F-D-4). 동명 terminal status가 있으면 그것으로, 없으면 COMPLETED.
# budget_exhausted/policy_drift/거부 run이 status=completed로 뭉쳐 거짓 completed가 되지 않게 한다.
_DEFAULT_LEASE_SECONDS = 600

# Local engineering defaults, not D66-10's as-yet-unmeasured processing SLO.
# Freeze separately from node RuntimeControlKnobs on the first outer claim.
DEFAULT_OUTER_RETRY_POLICY = RetryPolicy(
    max_retries=3,
    backoff_ms=30_000,
    retry_on=("provider_error", "storage_error", "timeout"),
)
_MAX_BACKOFF_MS = 300_000


def _validate_outer_retry_policy(policy: RetryPolicy) -> RetryPolicy:
    if (
        type(policy.max_retries) is not int
        or not 0 <= policy.max_retries <= 10
        or type(policy.backoff_ms) is not int
        or not 1000 <= policy.backoff_ms <= _MAX_BACKOFF_MS
        or type(policy.backoff_multiplier) not in (int, float)
        or not isfinite(policy.backoff_multiplier)
        or not 1 <= policy.backoff_multiplier <= 10
        or not isinstance(policy.retry_on, tuple)
        or not set(policy.retry_on) <= {"provider_error", "storage_error", "timeout"}
    ):
        raise ValueError("invalid bounded outer retry policy")
    return policy


@dataclass(frozen=True)
class FailureDisposition:
    retry_count: int
    delay_ms: int
    terminal: bool


def failure_disposition(
    policy: RetryPolicy,
    failure: FailureEnvelope,
    *,
    recorded_failures: int,
) -> FailureDisposition:
    """Only the locked durable count decides exhaustion, never a caller's count."""
    _validate_outer_retry_policy(policy)
    count = recorded_failures + 1
    terminal = (
        not failure.retryable
        or failure.failure_class not in policy.retry_on
        or count > policy.max_retries
    )
    delay = (
        0
        if terminal
        else min(_MAX_BACKOFF_MS, int(policy.backoff_ms * policy.backoff_multiplier ** (count - 1)))
    )
    return FailureDisposition(count, delay, terminal)


def _validate_lease_seconds(value: int) -> int:
    if type(value) is not int or not 30 <= value <= 3600:
        raise ValueError("lease_seconds must be an integer between 30 and 3600")
    return value


_TERMINAL_STATUS_BY_REASON: dict[str, str] = {
    RunStatus.BUDGET_EXHAUSTED.value: RunStatus.BUDGET_EXHAUSTED.value,
    RunStatus.APPROVAL_REJECTED.value: RunStatus.APPROVAL_REJECTED.value,
    RunStatus.POLICY_DENIED.value: RunStatus.POLICY_DENIED.value,
    RunStatus.MODEL_BLOCKED.value: RunStatus.MODEL_BLOCKED.value,
    RunStatus.POLICY_DRIFT.value: RunStatus.POLICY_DRIFT.value,
    RunStatus.TIMED_OUT.value: RunStatus.TIMED_OUT.value,
    RunStatus.FAILED.value: RunStatus.FAILED.value,
    RunStatus.CANCELLED.value: RunStatus.CANCELLED.value,
    TerminationReason.VERSION_UNAVAILABLE.value: RunStatus.FAILED.value,
}


@dataclass(frozen=True)
class ClaimedRun:
    """claim된 run 핸들 — driver가 구동할 최소 식별/버전."""

    run_id: str
    run_version: int
    status: str
    lease_owner: str = ""


class PostgresRunQueue:
    """RunQueue — graph_runs lease로 claim. conn_factory는 app role(또는 service-role) 커넥션."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        lease_seconds: int = _DEFAULT_LEASE_SECONDS,
        outer_retry_policy: RetryPolicy = DEFAULT_OUTER_RETRY_POLICY,
    ) -> None:
        self._connect = conn_factory
        self._lease_seconds = _validate_lease_seconds(lease_seconds)
        self._outer_retry_policy = _validate_outer_retry_policy(outer_retry_policy)

    def claim_due(
        self,
        worker_id: str,
        scope: Any,
        *,
        limit: int = 10,
        lease_seconds: int | None = None,
        exclude_run_ids: tuple[str, ...] = (),
        include_run_ids: tuple[str, ...] | None = None,
    ) -> tuple[ClaimedRun, ...]:
        """due/resumable run을 lease 획득하며 claim. 이미 유효 lease면 제외(이중 claim 0)."""
        if type(limit) is not int or not 0 <= limit <= 100:
            raise ValueError("limit must be an integer between zero and 100")
        if limit == 0 or include_run_ids == ():
            return ()
        effective_lease = _validate_lease_seconds(
            self._lease_seconds if lease_seconds is None else lease_seconds
        )
        # Materialize the locked batch once. A nested-loop semi join can rescan
        # an IN subquery and lease more rows than its LIMIT as prior rows change.
        stmt = (
            "WITH due AS MATERIALIZED ("
            "  SELECT candidate.run_id FROM graph_runs candidate"
            "  WHERE candidate.status = ANY(%(states)s)"
            "    AND candidate.execution_mode = 'live'"
            "    AND candidate.execution_backend = 'local'"
            "    AND candidate.stop_requested_at IS NULL"
            "    AND (candidate.retry_not_before IS NULL OR candidate.retry_not_before <= now())"
            "    AND (candidate.lease_owner IS NULL OR candidate.lease_expires_at < now())"
            "    AND candidate.run_id::text <> ALL(%(excluded)s::text[])"
            "    AND (%(included)s::text[] IS NULL OR candidate.run_id::text = ANY(%(included)s))"
            "    AND (COALESCE(candidate.runtime_identity->'authority_context'"
            "      ->>'authority_kind','') <> 'product_preparation' OR EXISTS ("
            "      SELECT 1 FROM schedule_approval_runtime_links link "
            "      WHERE link.tenant_id=candidate.tenant_id "
            "      AND link.run_id=candidate.run_id "
            "      AND candidate.runtime_identity->'authority_context'->>'preparation_kind' "
            "        = 'f03_schedule_approval'))"
            "  ORDER BY candidate.created_at"
            "  FOR UPDATE SKIP LOCKED"
            "  LIMIT %(limit)s"
            ") UPDATE graph_runs SET lease_owner = %(worker)s, "
            "lease_expires_at = now() + make_interval(secs => %(lease)s), "
            "outer_retry_policy = COALESCE(outer_retry_policy, %(retry_policy)s), "
            "run_version = run_version + 1, updated_at = now() "
            "WHERE run_id IN (SELECT run_id FROM due) "
            "RETURNING run_id, run_version, status"
        )
        params = {
            "worker": worker_id,
            "lease": effective_lease,
            "states": list(CLAIMABLE_STATES),
            "limit": limit,
            "excluded": list(exclude_run_ids),
            "included": None if include_run_ids is None else list(include_run_ids),
            "retry_policy": Jsonb(asdict(self._outer_retry_policy)),
        }
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            self._consume_abandoned_stop_requests(conn, scope, include_run_ids=include_run_ids)
            # Legacy v1/v2 runs lack the complete delegation freeze and cannot be
            # leased. Close them directly so one row cannot poison the claim batch.
            conn.execute(
                "UPDATE graph_runs SET status = 'failed', "
                "termination_reason = 'version_unavailable', lease_owner = NULL, "
                "lease_expires_at = NULL, run_version = run_version + 1, "
                # 🔒 활성 버전 **아래 전부**다 (PLAN_54 C3 Phase 2). `IN (1,2)` 로
                #    적어 두면 v3 이 legacy 가 되는 순간 그 행들이 조용히 큐에 남아
                #    영원히 claim 되지도, 종결되지도 않는다.
                "updated_at = now() "
                f"WHERE snapshot_schema_version < {ACTIVE_SNAPSHOT_SCHEMA_VERSION} "
                "AND execution_mode = 'live' AND status = ANY(%s) "
                "AND execution_backend = 'local' "
                "AND stop_requested_at IS NULL "
                "AND (lease_owner IS NULL OR lease_expires_at < now()) "
                "AND (%s::text[] IS NULL OR run_id::text = ANY(%s::text[]))",
                (list(CLAIMABLE_STATES), params["included"], params["included"]),
            )
            self._recover_expired_leases(conn, scope, include_run_ids=include_run_ids)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(stmt, params)
                rows = cur.fetchall()
        return tuple(
            ClaimedRun(
                run_id=str(r["run_id"]),
                run_version=r["run_version"],
                status=r["status"],
                lease_owner=worker_id,
            )
            for r in rows
        )

    def _recover_expired_leases(
        self, conn: Connection, scope: Any, *, include_run_ids: tuple[str, ...] | None = None
    ) -> None:
        """A hard exit also spends the retry allowance, once per abandoned lease.

        Row locks and a version/owner CAS fence the dead worker. Backoff starts
        at lease expiry, not observation time; lease renewals are never progress.
        Stop consumption runs first and always wins over this recovery path.
        """
        included = None if include_run_ids is None else list(include_run_ids)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT *, now() AS failure_at FROM graph_runs WHERE tenant_id=%s "
                "AND execution_mode='live' AND execution_backend='local' AND status=ANY(%s) "
                "AND stop_requested_at IS NULL AND lease_owner IS NOT NULL "
                "AND lease_expires_at <= now() "
                "AND (%s::text[] IS NULL OR run_id::text = ANY(%s::text[])) "
                "ORDER BY lease_expires_at FOR UPDATE SKIP LOCKED LIMIT 100",
                (str(scope.tenant_id), list(CLAIMABLE_STATES), included, included),
            )
            rows = cur.fetchall()
            failure = FailureEnvelope("timeout", True, 0, False, None, None)
            for row in rows:
                self._record_failure_locked(cur, dict(row), failure, abandoned=True)

    def record_failure(
        self,
        run_id: str,
        scope: Any,
        *,
        worker_id: str,
        run_version: int,
        failure: FailureEnvelope,
    ) -> FailureDisposition | None:
        """Persist disposition + audit checkpoint atomically under live authority.

        Duplicate reports, stale generations, expired owners and stopped runs
        return None. The caller must not release or assert progress in that case.
        """
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT *, now() AS failure_at FROM graph_runs WHERE tenant_id=%s "
                    "AND run_id=%s AND lease_owner=%s AND run_version=%s "
                    "AND lease_expires_at>now() AND stop_requested_at IS NULL "
                    "AND execution_mode='live' AND status=ANY(%s) FOR UPDATE",
                    (str(scope.tenant_id), run_id, worker_id, run_version, list(CLAIMABLE_STATES)),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                return self._record_failure_locked(cur, dict(row), failure)

    def _record_failure_locked(
        self,
        cur: Any,
        row: dict[str, Any],
        failure: FailureEnvelope,
        *,
        abandoned: bool = False,
    ) -> FailureDisposition | None:
        frozen = row["outer_retry_policy"]
        policy = (
            self._outer_retry_policy
            if frozen is None
            else RetryPolicy(
                max_retries=frozen["max_retries"],
                backoff_ms=frozen["backoff_ms"],
                backoff_multiplier=frozen["backoff_multiplier"],
                retry_on=tuple(frozen["retry_on"]),
            )
        )
        result = failure_disposition(policy, failure, recorded_failures=row["outer_failure_count"])
        reason = (
            "timed_out"
            if failure.failure_class == "timeout"
            else {
                "policy_denied": "policy_denied",
                "budget_exhausted": "budget_exhausted",
                "version_unavailable": "version_unavailable",
            }.get(failure.failure_class, "failed")
        )
        recorded = replace(
            failure,
            retry_count=result.retry_count,
            termination_candidate=(reason if result.terminal else None),
        )
        cur.execute(
            "UPDATE graph_runs SET outer_failure_count=%(count)s, "
            "outer_retry_policy=COALESCE(outer_retry_policy,%(policy)s), "
            "last_failure=%(failure)s, last_failure_at=%(failure_at)s, "
            "retry_not_before=CASE WHEN %(terminal)s THEN NULL ELSE "
            "%(base_time)s + make_interval(secs => %(delay)s) END, "
            "status=CASE WHEN %(terminal)s THEN %(status)s ELSE status END, "
            "termination_reason=CASE WHEN %(terminal)s THEN %(reason)s "
            "ELSE termination_reason END, "
            "lease_owner=NULL, lease_expires_at=NULL, run_version=run_version+1, updated_at=now() "
            "WHERE tenant_id=%(tenant)s AND run_id=%(run)s AND run_version=%(version)s "
            "AND lease_owner=%(owner)s AND stop_requested_at IS NULL "
            "AND execution_mode='live' AND status=ANY(%(states)s) "
            "AND ((%(abandoned)s AND lease_expires_at<=now()) OR "
            "(NOT %(abandoned)s AND lease_expires_at>now()))",
            {
                "count": result.retry_count,
                "policy": Jsonb(asdict(policy)),
                "failure": Jsonb(asdict(recorded)),
                "failure_at": row["failure_at"],
                "base_time": row["lease_expires_at"] if abandoned else row["failure_at"],
                "terminal": result.terminal,
                "delay": result.delay_ms / 1000.0,
                "status": _TERMINAL_STATUS_BY_REASON[reason],
                "reason": reason,
                "tenant": row["tenant_id"],
                "run": row["run_id"],
                "version": row["run_version"],
                "owner": row["lease_owner"],
                "states": list(CLAIMABLE_STATES),
                "abandoned": abandoned,
            },
        )
        if cur.rowcount != 1:
            return None
        event = "runtime.lease_expired" if abandoned else "runtime.run_failure"
        event += ".terminal" if result.terminal else ".retry_scheduled"
        cur.execute(
            "INSERT INTO graph_checkpoints(tenant_id,run_id,event_name,payload_ref) "
            "VALUES (%s,%s,%s,NULL)",
            (row["tenant_id"], row["run_id"], event),
        )
        return result

    @staticmethod
    def _consume_stop_locked(cur: Any, row: dict[str, Any], tenant_id: str) -> None:
        status = RunStatus(str(row["status"]))
        if status not in {RunStatus.CREATED, RunStatus.WAITING_APPROVAL, RunStatus.CANCELLING}:
            cur.execute(
                "UPDATE graph_runs SET status='cancelling',run_version=run_version+1,"
                "updated_at=now() WHERE tenant_id=%s AND run_id=%s AND status=%s",
                (tenant_id, row["run_id"], status.value),
            )
            if cur.rowcount != 1:
                raise RuntimeError("run stop transition lost its row lock")
        cur.execute(
            "UPDATE graph_runs SET status='cancelled',termination_reason='cancelled',"
            "stop_consumed_at=now(),lease_owner=NULL,lease_expires_at=NULL,"
            "run_version=run_version+1,updated_at=now() WHERE tenant_id=%s AND run_id=%s "
            "AND status=ANY(%s) AND stop_requested_at IS NOT NULL "
            "AND stop_consumed_at IS NULL",
            (
                tenant_id,
                row["run_id"],
                [
                    RunStatus.CREATED.value,
                    RunStatus.WAITING_APPROVAL.value,
                    RunStatus.CANCELLING.value,
                ],
            ),
        )
        if cur.rowcount != 1:
            raise RuntimeError("run stop consumption lost its row lock")
        cur.execute(
            "INSERT INTO graph_checkpoints(tenant_id,run_id,event_name,payload_ref) "
            "VALUES (%s,%s,'runtime.stop.cancelled',NULL)",
            (tenant_id, row["run_id"]),
        )

    def _consume_abandoned_stop_requests(
        self, conn: Connection, scope: Any, *, include_run_ids: tuple[str, ...] | None = None
    ) -> None:
        included = None if include_run_ids is None else list(include_run_ids)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT run_id,status FROM graph_runs WHERE stop_requested_at IS NOT NULL "
                "AND execution_backend='local' "
                "AND stop_consumed_at IS NULL AND status<>ALL(%s) "
                "AND (lease_owner IS NULL OR lease_expires_at<=now()) "
                "AND (%s::text[] IS NULL OR run_id::text = ANY(%s::text[])) "
                "ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 100",
                (list(s.value for s in TERMINAL_STATES), included, included),
            )
            for row in cur.fetchall():
                self._consume_stop_locked(cur, dict(row), str(scope.tenant_id))

    def consume_stop_request(
        self,
        run_id: str,
        scope: Any,
        *,
        worker_id: str,
        run_version: int,
        connection: Connection | None = None,
    ) -> bool:
        """Finish the current step, then consume only its fenced stop request."""

        with nullcontext(connection) if connection is not None else self._connect() as conn:
            with conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT run_id,status,lease_owner,stop_requested_run_version "
                        "FROM graph_runs WHERE run_id=%s FOR UPDATE",
                        (run_id,),
                    )
                    row = cur.fetchone()
                    if (
                        row is None
                        or row["status"] in {state.value for state in TERMINAL_STATES}
                        or row["lease_owner"] != worker_id
                        or row["stop_requested_run_version"] != run_version
                    ):
                        return False
                    self._consume_stop_locked(cur, dict(row), str(scope.tenant_id))
                    return True

    def renew(
        self,
        run_id: str,
        scope: Any,
        *,
        worker_id: str,
        run_version: int,
        lease_seconds: int | None = None,
    ) -> bool:
        """Extend a live lease without changing its fencing generation.

        An expired lease is never resurrected. The next worker must reclaim it,
        which increments ``run_version`` and fences the previous owner.
        """
        effective_lease = _validate_lease_seconds(
            self._lease_seconds if lease_seconds is None else lease_seconds
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            cur = conn.execute(
                "UPDATE graph_runs SET "
                "lease_expires_at = now() + make_interval(secs => %s), "
                "updated_at = now() WHERE run_id = %s AND lease_owner = %s "
                "AND run_version = %s AND lease_expires_at > now() "
                "AND stop_requested_at IS NULL "
                "AND execution_mode = 'live' AND status = ANY(%s)",
                (
                    effective_lease,
                    run_id,
                    worker_id,
                    run_version,
                    list(CLAIMABLE_STATES),
                ),
            )
            return cur.rowcount == 1

    def settle(
        self,
        run_id: str,
        scope: Any,
        *,
        worker_id: str,
        run_version: int,
        done: bool,
        termination_reason: str,
        event_name: str,
        payload_ref: str | None = None,
    ) -> bool:
        """Commit the driver's queue outcome and audit boundary together.

        A failed audit rolls back the transition, preserving the lease for the
        bounded failure recorder. A lost commit response leaves both records
        durable; a replacement worker cannot replay a terminal/waiting run.
        """
        status = None
        if done:
            status = _TERMINAL_STATUS_BY_REASON.get(termination_reason, RunStatus.COMPLETED.value)
        elif termination_reason == "waiting_approval":
            status = RunStatus.WAITING_APPROVAL.value
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            cur = conn.execute(
                "UPDATE graph_runs SET status=COALESCE(%s,status), "
                "termination_reason=CASE WHEN %s THEN %s ELSE termination_reason END, "
                "lease_owner=NULL,lease_expires_at=NULL, "
                "run_version=run_version+%s,updated_at=now() "
                "WHERE tenant_id=%s AND run_id=%s AND lease_owner=%s AND run_version=%s "
                "AND lease_expires_at>clock_timestamp() AND stop_requested_at IS NULL "
                "AND execution_mode='live' AND status=ANY(%s)",
                (
                    status,
                    done,
                    termination_reason,
                    int(status is not None),
                    scope.tenant_id,
                    run_id,
                    worker_id,
                    run_version,
                    list(CLAIMABLE_STATES),
                ),
            )
            if cur.rowcount != 1:
                return False
            conn.execute(
                "INSERT INTO graph_checkpoints(run_id,tenant_id,event_name,payload_ref) "
                "VALUES (%s,%s,%s,%s)",
                (run_id, scope.tenant_id, event_name, payload_ref),
            )
            return True

    def release(self, run_id: str, scope: Any, *, worker_id: str, run_version: int) -> bool:
        """부분 진행 후 lease 해제 — 다음 tick이 재개(status 유지)."""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            cur = conn.execute(
                "UPDATE graph_runs SET lease_owner = NULL, lease_expires_at = NULL, "
                "updated_at = now() "
                "WHERE run_id = %s AND lease_owner = %s AND run_version = %s "
                "AND lease_expires_at > now() AND stop_requested_at IS NULL",
                (run_id, worker_id, run_version),
            )
            return cur.rowcount == 1

    def park_waiting(self, run_id: str, scope: Any, *, worker_id: str, run_version: int) -> bool:
        """gate interrupt → WAITING_APPROVAL 주차(lease 해제). 승인 전까지 claim 제외(durable HITL).

        claim_due가 WAITING_APPROVAL을 제외하므로, 승인(mark_resuming)으로 RESUMING 전이되기 전엔
        다음 tick이 재구동하지 않는다(불필요한 재invoke 0). 종료 run은 건드리지 않는다(WHERE 가드).
        """
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            cur = conn.execute(
                "UPDATE graph_runs SET status = %s, lease_owner = NULL, "
                "lease_expires_at = NULL, run_version = run_version + 1, updated_at = now() "
                "WHERE run_id = %s AND lease_owner = %s AND run_version = %s "
                "AND lease_expires_at > now() "
                "AND stop_requested_at IS NULL "
                "AND status <> ALL(%s)",
                (
                    RunStatus.WAITING_APPROVAL.value,
                    run_id,
                    worker_id,
                    run_version,
                    list(s.value for s in TERMINAL_STATES),
                ),
            )
            return cur.rowcount == 1

    def mark_resuming(self, run_id: str, scope: Any) -> None:
        """승인 처리 — WAITING_APPROVAL → RESUMING(claim 가능). 사람 승인 게이트의 큐측 전이.

        WHERE status=WAITING_APPROVAL 가드로 미주차/종료 run의 오전이를 막는다. RESUMING은 claimable
        이라 다음 tick이 재claim해 durable checkpoint에서 resume한다(결정은 resume_resolver가 주입).
        """
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            conn.execute(
                "UPDATE graph_runs SET status = %s, lease_owner = NULL, "
                "lease_expires_at = NULL, run_version = run_version + 1, updated_at = now() "
                "WHERE run_id = %s AND status = %s AND stop_requested_at IS NULL",
                (RunStatus.RESUMING.value, run_id, RunStatus.WAITING_APPROVAL.value),
            )

    def complete(
        self,
        run_id: str,
        scope: Any,
        *,
        worker_id: str,
        run_version: int,
        connection: Connection | None = None,
        termination_reason: str = "completed",
    ) -> bool:
        """run 종료 — termination_reason에서 파생한 terminal status + lease 해제(재claim 불가).

        F-D-4: budget_exhausted/policy_drift 등 비정상 종료를 거짓 'completed' status로 덮지 않는다
        (reason↔status 정합). 매핑에 없는 reason은 COMPLETED. 워커 소유 종료라 도메인 transition을
        우회하는 raw 전이다(park_waiting/mark_resuming/processor와 일관 — 큐 계층 규약).
        """
        status = _TERMINAL_STATUS_BY_REASON.get(termination_reason, RunStatus.COMPLETED.value)
        with nullcontext(connection) if connection is not None else self._connect() as conn:
            with conn.transaction():
                scope.apply(conn)
                cur = conn.execute(
                    "UPDATE graph_runs SET status = %s, termination_reason = %s, "
                    "lease_owner = NULL, lease_expires_at = NULL, "
                    "run_version = run_version + 1, updated_at = now() "
                    "WHERE run_id = %s AND lease_owner = %s AND run_version = %s "
                    "AND lease_expires_at > now() "
                    "AND stop_requested_at IS NULL "
                    "AND status <> ALL(%s)",
                    (
                        status,
                        termination_reason,
                        run_id,
                        worker_id,
                        run_version,
                        list(s.value for s in TERMINAL_STATES),
                    ),
                )
                return cur.rowcount == 1
