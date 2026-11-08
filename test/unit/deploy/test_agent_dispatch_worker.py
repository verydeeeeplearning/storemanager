from types import SimpleNamespace

import pytest
from scripts.workers.run_agent_dispatcher import main
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.composition.agent_dispatch import (
    DispatchBindings,
    build_agent_dispatch_worker,
)


def test_worker_flag_is_closed_and_missing_assembly_never_runs():
    assert build_agent_dispatch_worker(flags=Plan40FeatureFlags({})) is None
    with pytest.raises(RuntimeError):
        build_agent_dispatch_worker(
            flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_DISPATCH": "true"})
        )
    assert main(build=lambda: None) == 2


def test_worker_does_one_bounded_pass_and_reports_partial_failure():
    bindings = DispatchBindings(
        queues=lambda: [], services=lambda who: None, owners=lambda who: None
    )
    worker = build_agent_dispatch_worker(
        bindings=bindings, flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_DISPATCH": "true"})
    )
    assert worker is not None and main(build=lambda: worker) == 0
    assert main(build=lambda: SimpleNamespace(run_once=lambda: {"errors": ["synthetic"]})) == 1
