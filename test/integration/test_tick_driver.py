import pytest
from src.infrastructure.deploy.contracts import (
    InMemoryRunQueue,
    OutboxRelay,
    RunQueueItem,
    checkpoint_schema_rollback_compatible,
)


@pytest.mark.readiness
def test_concurrent_tick_no_double_claim(monkeypatch):
    from src.infrastructure.composition import _outer_run_timing_from_env

    for name in (
        "NVIDIA_TIMEOUT_S",
        "NVIDIA_MAX_RETRIES",
        "INNER_AGENT_MAX_TURNS",
        "OUTER_RUN_LEASE_SECONDS",
        "OUTER_RUN_LEASE_HEARTBEAT_SECONDS",
        "TICK_LIVE_RUNS_PER_REQUEST",
        "TICK_REQUEST_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    timing = _outer_run_timing_from_env()
    assert timing.lease_seconds >= (
        timing.run_window_seconds + timing.safety_margin_seconds
    )
    assert timing.tick_timeout_seconds >= (
        timing.run_window_seconds * timing.live_runs_per_request
        + timing.safety_margin_seconds
    )

    queue = InMemoryRunQueue(
        {
            "run-1": RunQueueItem("run-1"),
            "run-2": RunQueueItem("run-2"),
        }
    )

    first = {item.run_id for item in queue.claim_due("tick-a", limit=10)}
    second = {item.run_id for item in queue.claim_due("tick-b", limit=10)}

    assert first == {"run-1", "run-2"}
    assert second == set()


def test_partial_progress_resumes_next_tick():
    queue = InMemoryRunQueue({"run-1": RunQueueItem("run-1", total_steps=2)})

    assert queue.advance_tick("tick-a") == ("run-1",)
    assert queue.runs["run-1"].checkpoint_step == 1
    assert not queue.runs["run-1"].completed

    assert queue.advance_tick("tick-b") == ("run-1",)
    assert queue.runs["run-1"].checkpoint_step == 2
    assert queue.runs["run-1"].completed


def test_visibility_timeout_reclaims():
    queue = InMemoryRunQueue({"run-1": RunQueueItem("run-1", claimed_by="tick-a")})
    assert queue.claim_due("tick-b") == ()

    queue.runs["run-1"].visibility_expired = True

    claimed = queue.claim_due("tick-b")
    assert tuple(item.run_id for item in claimed) == ("run-1",)
    assert queue.runs["run-1"].claimed_by == "tick-b"


def test_outbox_no_duplicate_dispatch_on_reclaim():
    relay = OutboxRelay()

    assert relay.dispatch_once(["notify:run-1", "notify:run-1"]) == ("notify:run-1",)
    assert relay.dispatch_once(["notify:run-1"]) == ()


@pytest.mark.readiness
def test_checkpoint_schema_rollback_compatible():
    assert checkpoint_schema_rollback_compatible(
        current_version=2,
        rollback_target_version=1,
        readable_by_current=[1, 2],
    )
    assert not checkpoint_schema_rollback_compatible(
        current_version=2,
        rollback_target_version=1,
        readable_by_current=[2],
    )
