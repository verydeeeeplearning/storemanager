"""`/tick` 자율 루프 한 패스 — claim→drive→checkpoint→outbox (PLAN_34 §3.2 · IMPL_TRAJECTORY A2).

Cloud Scheduler가 주기 호출하는 `/tick`의 본체. 한 패스에서 (a) due/resumable run을 claim,
(b) 각 run을 driver로 다음 interrupt/완료까지 구동, (c) 경계를 checkpoint, (d) Outbox 1패스.
멱등: lease 기반 claim(이중 처리 0) + outbox UNIQUE(중복 dispatch 0). wall-clock 상한 내 종료,
미완 run은 release되어 다음 tick이 이어받는다(부분 진행 durable). production composition은
실 LangGraph capability driver만 주입하며 seam driver는 테스트에서만 명시적으로 주입한다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.kernel.run_queue import ClaimedRun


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


@dataclass(frozen=True)
class TickReport:
    """tick 한 패스 결과 — 구동/완료 run + outbox dispatch 수."""

    advanced: tuple[str, ...]
    completed: tuple[str, ...]
    dispatched: int
    quota_denied: tuple[str, ...] = ()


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
) -> TickReport:
    """자율 루프 한 패스. 멱등(lease claim + outbox UNIQUE)."""
    claimed = queue.claim_due(worker_id, scope, limit=limit)
    advanced: list[str] = []
    completed: list[str] = []
    quota_denied: list[str] = []
    for run in claimed:
        if quota is not None:
            try:
                reservation = quota.reserve(run.run_id, scope)
            except Exception:
                # Quota storage is an admission boundary: if it is unavailable, do
                # not enter model/tool/outbox code and immediately make the run retryable.
                queue.release(
                    run.run_id,
                    scope,
                    worker_id=worker_id,
                    run_version=run.run_version,
                )
                raise
            if not reservation.allowed:
                # Cap denial is not a terminal run result.  Releasing the lease keeps
                # the run claimable after a policy change without executing its driver.
                if queue.release(
                    run.run_id,
                    scope,
                    worker_id=worker_id,
                    run_version=run.run_version,
                ):
                    quota_denied.append(run.run_id)
                continue
        try:
            outcome = driver(run, scope)
        except VersionUnavailable:
            # Missing version bundles are deterministic failures, not retryable provider errors.
            # Close the leased run before any model/tool/outbox execution.
            outcome = DriveOutcome(
                done=True,
                event_name="runtime.version_unavailable",
                termination_reason="version_unavailable",
            )
        if outcome.done:
            transitioned = queue.complete(
                run.run_id,
                scope,
                worker_id=worker_id,
                run_version=run.run_version,
                termination_reason=outcome.termination_reason,
            )
            if transitioned:
                run_store.checkpoint(run.run_id, outcome.event_name, outcome.payload_ref, scope)
                completed.append(run.run_id)
        elif outcome.termination_reason == "waiting_approval":
            transitioned = queue.park_waiting(
                run.run_id,
                scope,
                worker_id=worker_id,
                run_version=run.run_version,
            )  # gate → 승인 전까지 주차(claim 제외)
            if transitioned:
                run_store.checkpoint(run.run_id, outcome.event_name, outcome.payload_ref, scope)
        else:
            transitioned = queue.release(
                run.run_id,
                scope,
                worker_id=worker_id,
                run_version=run.run_version,
            )  # 부분 진행 → 다음 tick 재개
            if transitioned:
                run_store.checkpoint(run.run_id, outcome.event_name, outcome.payload_ref, scope)
        if transitioned:
            advanced.append(run.run_id)
    dispatched = outbox.dispatch(scope, dispatcher)
    return TickReport(
        advanced=tuple(advanced),
        completed=tuple(completed),
        dispatched=dispatched,
        quota_denied=tuple(quota_denied),
    )
