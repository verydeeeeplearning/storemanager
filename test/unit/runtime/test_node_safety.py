from __future__ import annotations

import pytest
from src.domain.errors import RunStopRequested
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.runtime.node_safety import (
    GraphNodeExecutionError,
    GraphRunStopped,
    GraphTransientNodeError,
    GraphVersionUnavailable,
    checkpoint_failure_reason,
    safe_graph_node,
)


def test_transient_error_is_sanitized_for_native_retry() -> None:
    secret = "provider-secret-detail"

    def node(_state, _runtime):
        raise TimeoutError(secret)

    with pytest.raises(GraphTransientNodeError) as exc_info:
        safe_graph_node("test", node)({}, None)

    assert secret not in str(exc_info.value)
    assert exc_info.value.__context__ is None
    assert checkpoint_failure_reason(exc_info.value) == "failed"
    assert checkpoint_failure_reason(repr(exc_info.value)) == "failed"


@pytest.mark.parametrize(
    ("error", "expected_type", "reason"),
    [
        (ValueError("deterministic"), GraphNodeExecutionError, "failed"),
        (VersionUnavailable("missing"), GraphVersionUnavailable, "version_unavailable"),
    ],
)
def test_non_transient_errors_are_never_marked_retryable(
    error: Exception,
    expected_type: type[Exception],
    reason: str,
) -> None:
    calls = 0

    def node(_state, _runtime):
        nonlocal calls
        calls += 1
        raise error

    with pytest.raises(expected_type) as exc_info:
        safe_graph_node("test", node)({}, None)

    assert calls == 1
    assert not isinstance(exc_info.value, GraphTransientNodeError)
    assert checkpoint_failure_reason(exc_info.value) == reason


def test_durable_stop_is_a_sanitized_cancelled_boundary() -> None:
    def node(_state, _runtime):
        raise RunStopRequested("actor-controlled reason must not enter checkpoint")

    with pytest.raises(GraphRunStopped) as exc_info:
        safe_graph_node("test", node)({}, None)

    assert "actor-controlled" not in str(exc_info.value)
    assert checkpoint_failure_reason(exc_info.value) == "cancelled"
