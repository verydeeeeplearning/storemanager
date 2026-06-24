import pytest
from src.infrastructure.deploy.contracts import DrainController


def test_sigterm_stops_new_claims():
    drain = DrainController()
    assert drain.claim("run-1")

    drain.begin_drain()

    assert not drain.accepting_new_claims
    assert not drain.claim("run-2")


@pytest.mark.readiness
def test_drain_loses_no_inflight_run():
    drain = DrainController()
    drain.claim("run-1", checkpoint_step=2)
    drain.claim("run-2", checkpoint_step=5)

    drain.begin_drain()
    drain.commit_node_boundary("run-1")
    drain.requeue_unfinished()

    assert drain.committed == {"run-1": 3}
    assert drain.durable_queue == {"run-2": 5}
    assert drain.lost_runs() == ()
