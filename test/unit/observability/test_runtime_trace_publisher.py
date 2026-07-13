from __future__ import annotations

from dataclasses import replace

import pytest
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.infrastructure.observability.runtime_trace import (
    RuntimeTracePublisher,
    TracePublishError,
    TrajectoryAppendResult,
    _validate_envelope,
)

from test.builders import make_identity, make_policy


def _policy():
    return make_policy(
        redaction_policy_ref="redact-contact-v1",
        trace_policy_ref="trace-redacted-v1",
    )


def _envelope(**overrides: object) -> ObservabilityEnvelope:
    identity = make_identity()
    policy = _policy()
    values: dict[str, object] = {
        "trace_id": identity.trace_id,
        "span_id": "span-1",
        "parent_span_id": None,
        "traceparent": None,
        "run_id": identity.run_id,
        "session_id": identity.session_id,
        "tenant_id": identity.tenant_id,
        "store_id": identity.store_id,
        "actor_id": identity.actor_id,
        "actor_role": identity.actor_role,
        "capability": "mon03",
        "event_seq": 1,
        "event_name": "agent.run",
        "span_kind": "agent.run",
        "started_at": "2026-07-13T00:00:00+00:00",
        "ended_at": None,
        "service_name": "store-os",
        "service_version": "1",
        "deployment_env": "test",
        "graph_version": identity.graph_version,
        "prompt_version": identity.prompt_version,
        "agent_version": identity.agent_version,
        "model_name": identity.model_name,
        "tool_registry_version": identity.tool_registry_version,
        "model_policy_version": identity.model_policy_version,
        "policy_snapshot_hash": policy.snapshot_hash,
        "data_class": "internal",
        "redaction_profile": "default",
        "redaction_policy_ref": policy.redaction_policy_ref,
        "trace_policy_ref": policy.trace_policy_ref,
        "retention_class": "trace_standard",
        "payload_ref": "artifact:result",
        "payload_ref_acl": "tenant:read",
        "cost_ref": None,
        "eval_ref": None,
    }
    values.update(overrides)
    return ObservabilityEnvelope(**values)  # type: ignore[arg-type]


class _Store:
    calls = 0

    def append(self, *_args: object, **_kwargs: object) -> TrajectoryAppendResult:
        self.calls += 1
        return TrajectoryAppendResult("event-1", True)


class _Otel:
    def __init__(self, result: bool = True) -> None:
        self.result = result
        self.calls = 0

    def export(self, *_args: object, **_kwargs: object) -> bool:
        self.calls += 1
        return self.result


class _LangSmith:
    def __init__(self, result: bool = True) -> None:
        self.result = result
        self.calls = 0

    def record_run(self, *_args: object, **_kwargs: object) -> bool:
        self.calls += 1
        return self.result


def test_runtime_trace_persists_then_fans_out_to_both_sinks() -> None:
    store, otel, langsmith = _Store(), _Otel(), _LangSmith()
    result = RuntimeTracePublisher(
        trajectory_store=store,
        otel_exporter=otel,
        langsmith_tracer=langsmith,
        fail_closed=True,
    ).publish(
        _envelope(),
        make_identity(),
        _policy(),
        baseline_ref="model-version:known-good-v1",
    )
    assert result.created
    assert (store.calls, otel.calls, langsmith.calls) == (1, 1, 1)


def test_runtime_trace_fail_closed_requires_both_external_sinks() -> None:
    with pytest.raises(TracePublishError, match="langsmith"):
        RuntimeTracePublisher(
            trajectory_store=_Store(),
            otel_exporter=_Otel(),
            langsmith_tracer=_LangSmith(False),
            fail_closed=True,
        ).publish(
            _envelope(),
            make_identity(),
            _policy(),
            baseline_ref="model-version:known-good-v1",
        )


def test_trace_opt_out_still_persists_without_external_sink_failure() -> None:
    store, otel, langsmith = _Store(), _Otel(False), _LangSmith(False)
    result = RuntimeTracePublisher(
        trajectory_store=store,
        otel_exporter=otel,
        langsmith_tracer=langsmith,
        fail_closed=True,
    ).publish(
        replace(_envelope(), trace_policy_ref="trace-off-v1"),
        make_identity(),
        _policy(),
        baseline_ref="model-version:known-good-v1",
    )
    assert result.created
    assert (store.calls, otel.calls, langsmith.calls) == (1, 0, 0)


def test_trace_binding_rejects_inline_refs_and_model_turn_without_cost_ref() -> None:
    with pytest.raises(ValueError, match="cost_ref"):
        _validate_envelope(
            replace(_envelope(), event_name="model.turn"),
            make_identity(),
            _policy(),
            "model-version:known-good-v1",
        )
    with pytest.raises(ValueError, match="payload_ref"):
        _validate_envelope(
            replace(_envelope(), payload_ref="raw user content"),
            make_identity(),
            _policy(),
            "model-version:known-good-v1",
        )
