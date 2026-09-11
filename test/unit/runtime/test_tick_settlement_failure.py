"""A run's post-driver storage failure cannot consume the next store's slot."""

from __future__ import annotations

import pytest
from psycopg import OperationalError
from src.infrastructure.runtime.tick import DriveOutcome, run_tick
from test.unit.runtime.test_tick_failure_isolation import FailureQueue
from test.unit.runtime.test_tick_outer_lease import _Outbox, _RunStore


@pytest.mark.parametrize(
    "boundary", ["consume_stop_request", "complete", "park_waiting", "release"]
)
def test_post_driver_failure_is_bounded_and_next_run_and_outbox_continue(boundary, caplog):
    queue, store, outbox = FailureQueue(), _RunStore(), _Outbox()
    original = getattr(queue, boundary, lambda *_args, **_kwargs: False)

    def fail_first(run_id, *args, **kwargs):
        if run_id == "broken":
            raise OperationalError("private settlement body")
        return original(run_id, *args, **kwargs)

    setattr(queue, boundary, fail_first)

    def driver(run, _scope):
        if run.run_id == "broken" and boundary == "park_waiting":
            return DriveOutcome(
                False, "agent.waiting_approval", termination_reason="waiting_approval"
            )
        if run.run_id == "broken" and boundary == "release":
            return DriveOutcome(False, "agent.pending")
        return DriveOutcome(True, "agent.completed")

    report = run_tick(
        queue=queue,
        run_store=store,
        outbox=outbox,
        driver=driver,
        dispatcher=lambda ref: ref,
        scope=object(),
        worker_id="worker",
        limit=2,
    )
    assert report.driven == ("broken", "healthy")
    assert report.retry_scheduled == ("broken",)
    assert report.completed == report.advanced == ("healthy",)
    assert len(queue.failures) == 1
    assert queue.failures[0].failure_class == "storage_error"
    assert store.checkpoints == ["healthy"]
    assert outbox.calls == 1
    assert "private settlement body" not in caplog.text


def test_unconfirmed_settlement_does_not_release_or_claim_safe_progress():
    queue, outbox = FailureQueue(record_error=True), _Outbox()

    def settle(run_id, *_args, **_kwargs):
        if run_id == "broken":
            raise OperationalError("private commit response")
        return True

    queue.settle = settle
    report = run_tick(
        queue=queue,
        run_store=_RunStore(),
        outbox=outbox,
        driver=lambda *_: DriveOutcome(True, "agent.completed"),
        dispatcher=lambda ref: ref,
        scope=object(),
        worker_id="worker",
        limit=2,
    )
    assert report.failure_recording_errors == ("broken",)
    assert report.completed == report.advanced == ("healthy",)
    assert queue.released == []
    assert outbox.calls == 1
