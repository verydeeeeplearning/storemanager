"""Trace export redaction contract."""

import pytest
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.domain.services.observability import prepare_trace_export

pytestmark = [pytest.mark.security, pytest.mark.readiness]


def _envelope(**overrides: object) -> ObservabilityEnvelope:
    base = dict(
        trace_id="trace-1",
        span_id="span-1",
        parent_span_id=None,
        traceparent=None,
        run_id="run-1",
        session_id="session-1",
        tenant_id="tenant-1",
        store_id=None,
        actor_id="actor-1",
        actor_role="owner",
        capability="manual_check",
        event_seq=1,
        event_name="trace.persist",
        span_kind="internal",
        started_at="2026-06-24T00:00:00Z",
        ended_at=None,
        service_name="store-os",
        service_version="v1",
        deployment_env="test",
        graph_version="graph-v1",
        prompt_version="prompt-v1",
        agent_version="agent-v1",
        model_name=None,
        tool_registry_version="tools-v1",
        model_policy_version="model-policy-v1",
        policy_snapshot_hash="policy-hash",
        data_class="internal",
        redaction_profile="default",
        redaction_policy_ref="redact-customer-v1",
        trace_policy_ref="trace-redacted-v1",
        retention_class="trace_standard",
        payload_ref="payload-1",
        payload_ref_acl="tenant:tenant-1",
        cost_ref=None,
        eval_ref=None,
    )
    base.update(overrides)
    return ObservabilityEnvelope(**base)  # type: ignore[arg-type]


def test_trace_redaction_and_tenant_optout():
    export = prepare_trace_export(
        _envelope(),
        {
            "message": "contact owner@example.com",
            "rrn_note": "staff id 880101-1234567",
            "public_note": "hello",
            "messages": ["010-1234-5678", "safe"],
            "nested": {"api_key": "sk-live-token"},
        },
    )
    assert export["external_export"] is True
    assert export["payload"] == {
        "message": "[REDACTED]",
        "rrn_note": "[REDACTED]",
        "public_note": "hello",
        "messages": ["[REDACTED]", "safe"],
        "nested": {"api_key": "[REDACTED]"},
    }
    assert "owner@example.com" not in str(export)
    assert "880101-1234567" not in str(export)
    assert "sk-live-token" not in str(export)
    assert "010-1234-5678" not in str(export)

    restricted = prepare_trace_export(
        _envelope(data_class="restricted", trace_policy_ref="trace-metadata-only-v1"),
        {"raw_note": "do not export"},
    )
    assert restricted["external_export"] is True
    assert restricted["payload"] is None
    assert restricted["attributes"]["langsmith.metadata.payload_ref"] == "payload-1"

    telemetry = prepare_trace_export(
        _envelope(
            redaction_policy_ref="redact-none-metadata-v1",
            trace_policy_ref="trace-telemetry-v1",
        ),
        {"prompt": "no payload for telemetry policy"},
    )
    assert telemetry["external_export"] is True
    assert telemetry["payload"] is None

    metadata_only = prepare_trace_export(
        _envelope(trace_policy_ref="trace-metadata-only-v1"),
        {"output": "no preview"},
    )
    assert metadata_only["external_export"] is True
    assert metadata_only["payload"] is None

    opted_out = prepare_trace_export(
        _envelope(trace_policy_ref="trace-off-v1"),
        {"message": "local only"},
        tenant_trace_enabled=False,
    )
    assert opted_out["external_export"] is False
    assert opted_out["payload"] is None

    with pytest.raises(ValueError):
        prepare_trace_export(_envelope(redaction_policy_ref="unknown"), {})
    with pytest.raises(ValueError):
        prepare_trace_export(_envelope(trace_policy_ref="unknown"), {})
