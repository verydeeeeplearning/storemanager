from __future__ import annotations

from collections.abc import Callable
from threading import Event, Lock
from time import monotonic

from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.tick import DriveOutcome, TickReport, run_tick


class _Queue:
    def __init__(
        self,
        run_ids: tuple[str, ...],
        *,
        renew_result: bool = True,
        renewed: Event | None = None,
    ) -> None:
        self._run_ids = run_ids
        self._leased: set[str] = set()
        self._lock = Lock()
        self._renew_result = renew_result
        self._renewed = renewed
        self.claim_limits: list[int] = []
        self.completed: list[str] = []
        self.released: list[str] = []

    def claim_due(
        self,
        _worker_id: str,
        _scope: object,
        *,
        limit: int,
        exclude_run_ids: tuple[str, ...],
    ) -> tuple[ClaimedRun, ...]:
        self.claim_limits.append(limit)
        with self._lock:
            for run_id in self._run_ids:
                if run_id not in self._leased and run_id not in exclude_run_ids:
                    self._leased.add(run_id)
                    return (ClaimedRun(run_id, 1, "running", "worker"),)
        return ()

    def renew(self, *_args: object, **_kwargs: object) -> bool:
        if self._renewed is not None:
            self._renewed.set()
        return self._renew_result

    def release(self, run_id: str, *_args: object, **_kwargs: object) -> bool:
        with self._lock:
            if run_id not in self._leased:
                return False
            self._leased.remove(run_id)
            self.released.append(run_id)
            return True

    def complete(self, run_id: str, *_args: object, **_kwargs: object) -> bool:
        with self._lock:
            if run_id not in self._leased:
                return False
            self._leased.remove(run_id)
            self.completed.append(run_id)
            return True

    def park_waiting(self, run_id: str, *_args: object, **_kwargs: object) -> bool:
        return self.complete(run_id)


class _RunStore:
    def __init__(self) -> None:
        self.checkpoints: list[str] = []

    def checkpoint(self, run_id: str, *_args: object) -> None:
        self.checkpoints.append(run_id)


class _Outbox:
    def __init__(self) -> None:
        self.calls = 0

    def dispatch(self, *_args: object, **_kwargs: object) -> int:
        self.calls += 1
        return 0


def _tick(
    queue: _Queue,
    driver: Callable[[ClaimedRun, object], DriveOutcome],
    *,
    limit: int = 1,
    heartbeat: float = 60.0,
    deadline: float | None = None,
    required_window: float = 0.0,
) -> tuple[TickReport, _RunStore, _Outbox]:
    store = _RunStore()
    outbox = _Outbox()
    report = run_tick(
        queue=queue,
        run_store=store,
        outbox=outbox,
        driver=driver,
        dispatcher=lambda ref: ref,
        scope=object(),
        worker_id="worker",
        limit=limit,
        lease_heartbeat_seconds=heartbeat,
        deadline_monotonic=deadline,
        required_run_window_seconds=required_window,
    )
    return report, store, outbox


def test_tick_claims_one_at_a_time_and_does_not_reclaim_released_run() -> None:
    queue = _Queue(("run-1", "run-2"))

    def driver(run: ClaimedRun, _scope: object) -> DriveOutcome:
        return DriveOutcome(run.run_id == "run-2", f"event:{run.run_id}")

    report, store, _outbox = _tick(queue, driver, limit=2)

    assert queue.claim_limits == [1, 1]
    assert report.claimed == ("run-1", "run-2")
    assert report.driven == ("run-1", "run-2")
    assert report.advanced == ("run-1", "run-2")
    assert queue.released == ["run-1"]
    assert queue.completed == ["run-2"]
    assert store.checkpoints == ["run-1", "run-2"]


def test_tick_renews_lease_while_driver_is_blocked() -> None:
    renewed = Event()
    queue = _Queue(("run-1",), renewed=renewed)

    def driver(_run: ClaimedRun, _scope: object) -> DriveOutcome:
        assert renewed.wait(1.0)
        return DriveOutcome(True, "done")

    report, store, _outbox = _tick(queue, driver, heartbeat=0.01)

    assert report.lease_lost == ()
    assert queue.completed == ["run-1"]
    assert store.checkpoints == ["run-1"]


def test_tick_never_transitions_or_checkpoints_after_lease_loss() -> None:
    renewed = Event()
    queue = _Queue(("run-1",), renew_result=False, renewed=renewed)

    def driver(_run: ClaimedRun, _scope: object) -> DriveOutcome:
        assert renewed.wait(1.0)
        return DriveOutcome(True, "done")

    report, store, _outbox = _tick(queue, driver, heartbeat=0.01)

    assert report.lease_lost == ("run-1",)
    assert queue.completed == []
    assert queue.released == []
    assert store.checkpoints == []


def test_tick_consumes_a_fenced_stop_before_any_normal_post_step_transition() -> None:
    queue = _Queue(("run-1",))
    consumed: list[tuple[str, int]] = []

    def consume(run_id: str, _scope: object, *, worker_id: str, run_version: int) -> bool:
        assert worker_id == "worker"
        consumed.append((run_id, run_version))
        return True

    queue.consume_stop_request = consume  # type: ignore[attr-defined]
    report, store, _outbox = _tick(
        queue,
        lambda *_args: DriveOutcome(False, "pure-step-finished"),
    )

    assert consumed == [("run-1", 1)]
    assert report.advanced == ("run-1",)
    assert report.completed == ("run-1",)
    assert queue.completed == []
    assert queue.released == []
    assert store.checkpoints == []  # queue consumption owns the atomic checkpoint


def test_tick_does_not_claim_when_provider_window_cannot_fit() -> None:
    queue = _Queue(("run-1",))
    report, _store, outbox = _tick(
        queue,
        lambda *_args: DriveOutcome(True, "done"),
        deadline=monotonic() + 0.01,
        required_window=1.0,
    )

    assert report.claimed == ()
    assert report.driven == ()
    assert report.deadline_exhausted is True
    assert queue.claim_limits == []
    assert outbox.calls == 1


def test_quota_denial_does_not_consume_live_driver_budget() -> None:
    queue = _Queue(("denied", "allowed"))

    class Quota:
        def reserve(self, run_id: str, _scope: object) -> object:
            return type("Reservation", (), {"allowed": run_id == "allowed"})()

    store = _RunStore()
    outbox = _Outbox()
    calls: list[str] = []
    report = run_tick(
        queue=queue,
        run_store=store,
        outbox=outbox,
        quota=Quota(),
        driver=lambda run, _scope: (
            calls.append(run.run_id) or DriveOutcome(True, "done")
        ),
        dispatcher=lambda ref: ref,
        scope=object(),
        worker_id="worker",
        limit=1,
    )

    assert report.claimed == ("denied", "allowed")
    assert report.driven == ("allowed",)
    assert report.quota_denied == ("denied",)
    assert calls == ["allowed"]
