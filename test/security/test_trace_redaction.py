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
    assert restricted["attributes"]["storeos.payload_ref"] == "payload-1"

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


def test_manager_metrics_only_policy_exports_attributes_without_any_body():
    """매니저 정책 ref `metrics-only-v1` 은 속성만 내보내고 본문은 어떤 경우에도 싣지 않는다.

    결정(2026-10-10): payload mode `none`. 본문 계열 payload 가 들어와도, 비밀이 아닌
    일반 문장이어도 내보내지 않는다. 테넌트가 국외 전송을 끄면 속성도 나가지 않는다.
    """
    canary = "CANARY-BODY-0b6e44d1-본문"
    envelope = _envelope(
        trace_policy_ref="metrics-only-v1",
        redaction_policy_ref="redact-contact-v1",
        data_class="internal",
        actor_id="actor-secret-1",
        payload_ref="sha256:" + "c" * 64,
    )

    export = prepare_trace_export(
        envelope,
        {"input": canary, "output": canary, "tool_args": {"text": canary}, "messages": [canary]},
    )

    assert export["external_export"] is True
    assert export["payload"] is None
    assert canary not in str(export)
    assert "actor-secret-1" not in str(export)
    assert not any("actor" in key or "user" in key for key in export["attributes"])

    opted_out = prepare_trace_export(envelope, {"input": canary}, tenant_trace_enabled=False)
    assert opted_out["external_export"] is False
    assert opted_out["payload"] is None
