"""Required agent trace span catalog and event ordering."""

import pytest
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.domain.services.observability import (
    REQUIRED_SPAN_NAMES,
    has_model_trace_event_order,
    prepare_trace_export,
)

pytestmark = [pytest.mark.integration]


def _envelope(**overrides: object) -> ObservabilityEnvelope:
    base = dict(
        trace_id="trace-1",
        span_id="span-1",
        parent_span_id=None,
        traceparent="00-trace-span-01",
        run_id="run-1",
        session_id="session-1",
        tenant_id="tenant-1",
        store_id="store-1",
        actor_id="actor-1",
        actor_role="owner",
        capability="manual_check",
        event_seq=1,
        event_name="model.turn",
        span_kind="llm",
        started_at="2026-06-25T00:00:00Z",
        ended_at=None,
        service_name="store-os",
        service_version="v1",
        deployment_env="test",
        graph_version="graph-v1",
        prompt_version="prompt-v1",
        agent_version="agent-v1",
        model_name="claude",
        tool_registry_version="tools-v1",
        model_policy_version="model-policy-v1",
        policy_snapshot_hash="policy-hash",
        data_class="internal",
        redaction_profile="default",
        redaction_policy_ref="redact-none-metadata-v1",
        trace_policy_ref="trace-redacted-v1",
        retention_class="telemetry_short",
        payload_ref="payload:1",
        payload_ref_acl="tenant:tenant-1",
        cost_ref=None,
        eval_ref="eval:1",
    )
    base.update(overrides)
    return ObservabilityEnvelope(**base)  # type: ignore[arg-type]


@pytest.mark.readiness
def test_required_privacy_redaction_model_eval_trace_event_order():
    events = (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "trace.persist",
    )

    assert set(REQUIRED_SPAN_NAMES) >= set(events)
    assert has_model_trace_event_order(events)
    assert not has_model_trace_event_order(("model.turn", "redaction.apply", "trace.persist"))


def test_trace_payloads_store_redacted_refs_not_raw_pii():
    export = prepare_trace_export(
        _envelope(data_class="confidential"),
        {"phone": "010-1234-5678", "memo": "call me"},
    )

    assert export["payload"] is None
    assert export["attributes"]["langsmith.metadata.payload_ref"] == "payload:1"
    assert export["attributes"]["langsmith.metadata.payload_ref_acl"] == "tenant:tenant-1"
