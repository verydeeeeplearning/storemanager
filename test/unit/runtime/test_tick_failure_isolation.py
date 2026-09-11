from __future__ import annotations

from types import SimpleNamespace

import pytest
from psycopg import OperationalError
from src.infrastructure.runtime import tick
from test.unit.runtime.test_tick_outer_lease import _Outbox, _Queue, _RunStore


class FailureQueue(_Queue):
    def __init__(self, *, record_error=False, lost=False):
        super().__init__(("broken", "healthy"))
        self.failures = []
        self.record_error = record_error
        self.lost = lost

    def record_failure(self, run_id, scope, *, worker_id, run_version, failure):
        assert (worker_id, run_version) == ("worker", 1)
        self.failures.append(failure)
        if self.record_error:
            raise OperationalError("private database contents")
        if self.lost:
            return None
        return SimpleNamespace(terminal=not failure.retryable)


def run_failure(*, error=None, limit=2, queue=None, on_drive_started=None):
    queue = queue or FailureQueue()
    outbox, store = _Outbox(), _RunStore()

    def driver(run, scope):
        if run.run_id == "broken":
            raise error or TimeoutError("private provider response")
        return tick.DriveOutcome(True, "healthy.done")

    kwargs = {} if on_drive_started is None else {"on_drive_started": on_drive_started}
    report = tick.run_tick(
        queue=queue,
        run_store=store,
        outbox=outbox,
        driver=driver,
        dispatcher=lambda ref: ref,
        scope=object(),
        worker_id="worker",
        limit=limit,
        **kwargs,
    )
    return report, queue, store, outbox


def test_transient_failure_does_not_starve_next_run_or_outbox():
    report, queue, store, outbox = run_failure()
    assert report.driven == ("broken", "healthy")
    assert report.retry_scheduled == ("broken",)
    assert report.completed == ("healthy",)
    assert report.advanced == ("healthy",)
    assert queue.released == []
    assert store.checkpoints == ["healthy"]  # failure checkpoint belongs to the atomic queue CAS
    assert outbox.calls == 1
    assert queue.failures[0].failure_class == "timeout"


def test_failed_attempt_consumes_global_budget_and_is_observed_before_driver():
    attempts = []
    report, _, _, _ = run_failure(limit=1, on_drive_started=attempts.append)
    assert report.driven == ("broken",)
    assert attempts == ["broken"]


def test_deterministic_failure_is_terminal_and_does_not_retry():
    report, queue, _, outbox = run_failure(error=ValueError("private bad argument"))
    assert report.failed == ("broken",)
    assert report.retry_scheduled == ()
    assert report.completed == ("broken", "healthy")
    assert queue.failures[0].retryable is False
    assert outbox.calls == 1


@pytest.mark.parametrize("record_error,lost", [(True, False), (False, True)])
def test_unconfirmed_failure_never_releases_or_reports_safe_progress(record_error, lost):
    report, queue, store, outbox = run_failure(
        queue=FailureQueue(record_error=record_error, lost=lost)
    )
    assert report.driven == ("broken", "healthy")
    assert report.advanced == ("healthy",)
    assert report.completed == ("healthy",)
    assert report.retry_scheduled == ()
    assert report.failure_recording_errors == (("broken",) if record_error else ())
    assert report.lease_lost == (("broken",) if lost else ())
    assert queue.released == []
    assert store.checkpoints == ["healthy"]
    assert outbox.calls == 1


def test_stop_wins_over_driver_failure():
    queue = FailureQueue()
    queue.consume_stop_request = lambda *_args, **_kwargs: True
    report, queue, _, _ = run_failure(queue=queue, limit=1)
    assert queue.failures == []
    assert report.completed == ("broken",)
    assert report.retry_scheduled == ()


@pytest.mark.parametrize(
    "error,kind,retryable",
    [
        (TimeoutError("secret"), "timeout", True),
        (OperationalError("secret"), "storage_error", True),
        (ConnectionError("secret"), "provider_error", True),
        (RuntimeError("timeout provider unavailable"), "tool_error", False),
        (ValueError("secret"), "tool_error", False),
    ],
)
def test_failure_classification_uses_types_and_never_exception_text(error, kind, retryable):
    failure = tick.classify_run_failure(error)
    assert failure.failure_class == kind
    assert failure.retryable is retryable
    assert "secret" not in repr(failure)


def test_sanitized_driver_failure_preserves_typed_retry_metadata():
    from src.infrastructure.agents.tick_driver import _sanitized

    failure = tick.classify_run_failure(_sanitized(TimeoutError("private body")))
    assert failure.failure_class == "timeout"
    assert failure.retryable is True


def test_attempt_observation_survives_outbox_failure_after_driver_failure():
    queue, attempts = FailureQueue(), []

    class BrokenOutbox:
        def dispatch(self, *_args, **_kwargs):
            raise OperationalError("outbox unavailable")

    def driver(*_args):
        raise TimeoutError("private response")

    with pytest.raises(OperationalError):
        tick.run_tick(
            queue=queue,
            run_store=_RunStore(),
            outbox=BrokenOutbox(),
            driver=driver,
            dispatcher=lambda ref: ref,
            scope=object(),
            worker_id="worker",
            limit=1,
            on_drive_started=attempts.append,
        )
    assert attempts == ["broken"]


def test_heartbeat_loss_during_failure_never_records_or_releases():
    from threading import Event

    renewed = Event()
    queue = FailureQueue()
    queue._renew_result = False
    queue._renewed = renewed

    def driver(*_args):
        assert renewed.wait(1.0)
        raise TimeoutError("private response")

    report = tick.run_tick(
        queue=queue,
        run_store=_RunStore(),
        outbox=_Outbox(),
        driver=driver,
        dispatcher=lambda ref: ref,
        scope=object(),
        worker_id="worker",
        limit=1,
        lease_heartbeat_seconds=0.01,
    )
    assert report.lease_lost == ("broken",)
    assert report.completed == ()
    assert report.retry_scheduled == ()
    assert queue.failures == []
    assert queue.released == []
