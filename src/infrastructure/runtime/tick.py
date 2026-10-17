"""`/tick` 자율 루프 한 패스 — claim→drive→checkpoint→outbox (PLAN_34 §3.2 · IMPL_TRAJECTORY A2).

Cloud Scheduler가 주기 호출하는 `/tick`의 본체. 한 패스에서 (a) due/resumable run을 claim,
(b) 각 run을 driver로 다음 interrupt/완료까지 구동, (c) 경계를 checkpoint, (d) Outbox 1패스.
멱등: lease 기반 claim(이중 처리 0) + outbox UNIQUE(중복 dispatch 0). wall-clock 상한 내 종료,
미완 run은 release되어 다음 tick이 이어받는다(부분 진행 durable). production composition은
실 LangGraph capability driver만 주입하며 seam driver는 테스트에서만 명시적으로 주입한다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event, Thread
from time import monotonic
from typing import Any

from psycopg import InterfaceError, OperationalError

from src.domain.errors import (
    AgentRuntimeUnavailable,
    BudgetExhausted,
    CrossTenantAccess,
    InvalidValue,
    PermissionDenied,
    ToolPolicyDenied,
)
from src.domain.interfaces.ports import FailureEnvelope
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.model.resilient_provider import _transient_exc_types

_log = logging.getLogger("storeos.runtime.tick")


def _safe_failure_detail(exc: Exception) -> str:
    """Expose only Store OS-authored diagnostics; never copy provider text."""
    if isinstance(exc, AgentRuntimeUnavailable):
        return "AgentRuntimeUnavailable (PLAN_45)"
    if isinstance(exc, InvalidValue) and str(exc).startswith("no agent instruction mapped"):
        return str(exc)
    if isinstance(exc, ToolPolicyDenied):
        # 코드는 닫힌 어휘의 상수다. 메시지는 도구 이름 같은 값을 담을 수 있어 싣지 않는다.
        return f"{type(exc).__name__}:{exc.reason_code}"
    return type(exc).__name__


def classify_run_failure(exc: Exception) -> FailureEnvelope:
    """Typed classification before sanitization; never infer retry from error text.

    An unrecognized error is deterministic for outer retry purposes. A failed
    provider's own retry loop does not replace the durable outer-run bound.
    """
    preserved = getattr(exc, "failure", None)
    if isinstance(preserved, FailureEnvelope):
        return preserved
    kind: Any = "tool_error"
    if isinstance(exc, (OperationalError, InterfaceError)):
        kind = "storage_error"
    elif isinstance(exc, TimeoutError):
        kind = "timeout"
    elif isinstance(exc, _transient_exc_types()):
        kind = "provider_error"
    elif isinstance(exc, (PermissionDenied, CrossTenantAccess)):
        kind = "policy_denied"
    elif isinstance(exc, BudgetExhausted):
        kind = "budget_exhausted"
    elif isinstance(exc, VersionUnavailable):
        kind = "version_unavailable"
    return FailureEnvelope(
        failure_class=kind,
        retryable=kind in {"provider_error", "storage_error", "timeout"},
        retry_count=0,
        degraded_mode=False,
        child_run_id=None,
        termination_candidate=None,
    )


@dataclass(frozen=True)
class DriveOutcome:
    """driver가 run 1스텝 구동 후 반환 — 완료 여부 + 기록할 경계."""

    done: bool
    event_name: str
    payload_ref: str | None = None
    termination_reason: str = "completed"


# driver(claimed, scope) -> DriveOutcome. Phase B에서 langgraph StateGraph 어댑터로 교체.
GraphDriver = Callable[[ClaimedRun, Any], DriveOutcome]
# outbox dispatcher(payload_ref) -> raw_response_ref (OutboxService.Dispatcher).
Dispatcher = Callable[[str], str]


class _LeaseHeartbeat:
    """Renew one claimed run while synchronous provider/tool work is in flight."""

    def __init__(
        self,
        *,
        queue: Any,
        run: ClaimedRun,
        scope: Any,
        worker_id: str,
        interval_seconds: float,
    ) -> None:
        self._queue = queue
        self._run = run
        self._scope = scope
        self._worker_id = worker_id
        self._interval = interval_seconds
        self._stop = Event()
        self._lost = Event()
        self._thread = Thread(
            target=self._run_loop,
            name=f"lease-heartbeat:{run.run_id}",
            daemon=True,
        )

    @property
    def lost(self) -> bool:
        return self._lost.is_set()

    def __enter__(self) -> _LeaseHeartbeat:
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._stop.set()
        self._thread.join(timeout=max(1.0, min(self._interval, 5.0)))
        if self._thread.is_alive():
            self._lost.set()

    def _run_loop(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                renewed = self._queue.renew(
                    self._run.run_id,
                    self._scope,
                    worker_id=self._worker_id,
                    run_version=self._run.run_version,
                )
            except Exception as exc:
                # lease 갱신 실패 원인(연결 단절 vs CAS 패배)을 남긴다 — 진단 #18. fail-closed 유지.
                _log.warning(
                    "tick lease renew failed run=%s (%s)", self._run.run_id, type(exc).__name__
                )
                renewed = False
            if not renewed:
                self._lost.set()
                return


@dataclass(frozen=True)
class TickReport:
    """tick 한 패스 결과 — 구동/완료 run + outbox dispatch 수.

    ``completed`` 는 terminal 전이된 run 전부다(failed/policy_denied 등 포함) —
    성공 여부는 graph_runs.termination_reason 이 정본이다.
    """

    advanced: tuple[str, ...]
    completed: tuple[str, ...]
    dispatched: int
    quota_denied: tuple[str, ...] = ()
    claimed: tuple[str, ...] = ()
    driven: tuple[str, ...] = ()
    lease_lost: tuple[str, ...] = ()
    deadline_exhausted: bool = False
    retry_scheduled: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    failure_recording_errors: tuple[str, ...] = ()


def run_tick(
    *,
    queue: Any,
    run_store: Any,
    outbox: Any,
    driver: GraphDriver,
    dispatcher: Dispatcher,
    scope: Any,
    worker_id: str,
    limit: int = 10,
    quota: Any | None = None,
    lease_heartbeat_seconds: float = 60.0,
    deadline_monotonic: float | None = None,
    required_run_window_seconds: float = 0.0,
    on_drive_started: Callable[[str], None] | None = None,
    on_run_failed: Callable[[str, Any], None] | None = None,
) -> TickReport:
    """자율 루프 한 패스. 멱등(lease claim + outbox UNIQUE).

    `on_run_failed(run_id, scope)` 는 실패가 **종결**로 확정된 run 마다 한 번 불린다
    (`record_failure` 의 `terminal`). 재시도 예정인 실패에서는 부르지 않는다. 관측 전용 훅이라
    예외는 삼킨다. 이 훅은 업무를 다시 실행하거나 run 상태를 바꾸지 않는다.
    """
    if type(limit) is not int or not 0 <= limit <= 100:
        raise ValueError("limit must be an integer between zero and 100")
    if lease_heartbeat_seconds <= 0:
        raise ValueError("lease_heartbeat_seconds must be positive")
    if required_run_window_seconds < 0:
        raise ValueError("required_run_window_seconds must be non-negative")
    advanced: list[str] = []
    completed: list[str] = []
    quota_denied: list[str] = []
    claimed_ids: list[str] = []
    driven_ids: list[str] = []
    lease_lost: list[str] = []
    retry_scheduled: list[str] = []
    failed: list[str] = []
    failure_recording_errors: list[str] = []
    deadline_exhausted = False
    # Quota-denied rows do not enter the graph and therefore must not consume the
    # expensive live-run budget.  Bound the admission scan so a tenant with many
    # denied rows cannot monopolize one scheduler request.
    max_claims = min(100, max(limit, limit * 10))
    while len(driven_ids) < limit and len(claimed_ids) < max_claims:
        if (
            deadline_monotonic is not None
            and monotonic() + required_run_window_seconds > deadline_monotonic
        ):
            deadline_exhausted = True
            break
        claimed = queue.claim_due(
            worker_id,
            scope,
            limit=1,
            exclude_run_ids=tuple(claimed_ids),
        )
        if not claimed:
            break
        if len(claimed) != 1:
            raise RuntimeError("RunQueue violated single-claim contract")
        run = claimed[0]
        claimed_ids.append(run.run_id)
        heartbeat = _LeaseHeartbeat(
            queue=queue,
            run=run,
            scope=scope,
            worker_id=worker_id,
            interval_seconds=lease_heartbeat_seconds,
        )
        reservation = None
        outcome: DriveOutcome | None = None
        failure: FailureEnvelope | None = None
        try:
            with heartbeat:
                if quota is not None:
                    reservation = quota.reserve(run.run_id, scope)
                if reservation is None or reservation.allowed:
                    driven_ids.append(run.run_id)
                    # Account before invoke, even if a later storage/outbox failure
                    # prevents this tenant from returning a TickReport.
                    if on_drive_started is not None:
                        on_drive_started(run.run_id)
                    try:
                        outcome = driver(run, scope)
                        if outcome is None:
                            raise RuntimeError("driver returned no outcome")
                    except VersionUnavailable as exc:
                        # Missing version bundles are deterministic, not retryable.
                        # 무음 terminal 전이 금지 — 진단 가능하도록 사유를 남긴다.
                        _log.warning("tick driver version unavailable run=%s: %s", run.run_id, exc)
                        outcome = DriveOutcome(
                            done=True,
                            event_name="runtime.version_unavailable",
                            termination_reason="version_unavailable",
                        )
        except Exception as exc:
            failure = classify_run_failure(exc)
            _log.warning(
                "tick run failed run=%s failure_class=%s error=%s",
                run.run_id,
                failure.failure_class,
                _safe_failure_detail(exc),
            )
        try:
            consume_stop = getattr(queue, "consume_stop_request", None)
            if callable(consume_stop) and consume_stop(
                run.run_id,
                scope,
                worker_id=worker_id,
                run_version=run.run_version,
            ):
                advanced.append(run.run_id)
                completed.append(run.run_id)
                continue
            if not heartbeat.lost and failure is None:
                if reservation is not None and not reservation.allowed:
                    if queue.release(
                        run.run_id, scope, worker_id=worker_id, run_version=run.run_version
                    ):
                        quota_denied.append(run.run_id)
                    continue
                if outcome is None:
                    raise RuntimeError("driver returned no outcome")
                if _settle_outcome(queue, run_store, run, scope, worker_id, outcome):
                    advanced.append(run.run_id)
                    if outcome.done:
                        completed.append(run.run_id)
                continue
        except Exception as exc:
            # Post-driver storage is part of the same bounded attempt. Preserve
            # the original driver failure if the stop check also becomes unavailable.
            if failure is None:
                failure = classify_run_failure(exc)
            _log.warning(
                "tick settlement failed run=%s failure_class=%s error=%s",
                run.run_id,
                failure.failure_class,
                _safe_failure_detail(exc),
            )
        if heartbeat.lost:
            lease_lost.append(run.run_id)
            continue
        if failure is not None:
            try:
                disposition = queue.record_failure(
                    run.run_id,
                    scope,
                    worker_id=worker_id,
                    run_version=run.run_version,
                    failure=failure,
                )
            except Exception as exc:
                # A commit response may have been lost. Do not release or invent
                # success; the durable row/expired-lease recovery is authoritative.
                _log.warning(
                    "tick failure recording failed run=%s (%s)", run.run_id, type(exc).__name__
                )
                failure_recording_errors.append(run.run_id)
                continue
            if disposition is None:
                lease_lost.append(run.run_id)
            elif disposition.terminal:
                failed.append(run.run_id)
                completed.append(run.run_id)
                _notify_run_failed(on_run_failed, run.run_id, scope)
            else:
                retry_scheduled.append(run.run_id)
            continue
    if quota_denied:
        # 거부된 run 은 닫히지 않고 다음 날짜에 구동된다. 이유를 로그에 한 회차 한 줄로 남긴다.
        _log.warning("tick daily run cap held runs=%d first=%s", len(quota_denied), quota_denied[0])
    dispatched = outbox.dispatch(scope, dispatcher, include_failed=True)
    return TickReport(
        advanced=tuple(advanced),
        completed=tuple(completed),
        dispatched=dispatched,
        quota_denied=tuple(quota_denied),
        claimed=tuple(claimed_ids),
        driven=tuple(driven_ids),
        lease_lost=tuple(lease_lost),
        deadline_exhausted=deadline_exhausted,
        retry_scheduled=tuple(retry_scheduled),
        failed=tuple(failed),
        failure_recording_errors=tuple(failure_recording_errors),
    )


def _notify_run_failed(hook: Callable[[str, Any], None] | None, run_id: str, scope: Any) -> None:
    """종결 실패를 관측 훅에 알린다. 훅의 실패는 tick 을 막지 않는다."""
    if hook is None:
        return
    try:
        hook(run_id, scope)
    except Exception as exc:  # noqa: BLE001 -- 관측 훅이 tick 정산을 막지 않는다
        _log.warning("tick failed-run hook raised run=%s (%s)", run_id, type(exc).__name__)


def _settle_outcome(
    queue: Any,
    run_store: Any,
    run: ClaimedRun,
    scope: Any,
    worker_id: str,
    outcome: DriveOutcome,
) -> bool:
    settle = getattr(queue, "settle", None)
    if callable(settle):
        return bool(
            settle(
                run.run_id,
                scope,
                worker_id=worker_id,
                run_version=run.run_version,
                done=outcome.done,
                termination_reason=outcome.termination_reason,
                event_name=outcome.event_name,
                payload_ref=outcome.payload_ref,
            )
        )
    # Compatibility for in-memory queue adapters. Production persists both
    # records in PostgresRunQueue.settle's single transaction.
    if outcome.done:
        transitioned = queue.complete(
            run.run_id,
            scope,
            worker_id=worker_id,
            run_version=run.run_version,
            termination_reason=outcome.termination_reason,
        )
    elif outcome.termination_reason == "waiting_approval":
        transitioned = queue.park_waiting(
            run.run_id,
            scope,
            worker_id=worker_id,
            run_version=run.run_version,
        )
    else:
        transitioned = queue.release(
            run.run_id,
            scope,
            worker_id=worker_id,
            run_version=run.run_version,
        )
    if transitioned:
        run_store.checkpoint(run.run_id, outcome.event_name, outcome.payload_ref, scope)
    return bool(transitioned)
