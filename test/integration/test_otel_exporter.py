"""OtelTraceExporter — envelope→OTLP span(redaction 유지·env-gated) (PLAN_29 · IMPL_TRAJECTORY D1).

도메인 fail-closed 경계(prepare_trace_export)를 소비해 OTLP span을 낸다. PII는 redaction된 채로만
속성에 실리고, trace-off/endpoint 미설정이면 no-op. InMemorySpanExporter로 검증(collector 불요).
"""

import json

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.infrastructure.observability.otel_exporter import OtelTraceExporter

pytestmark = pytest.mark.integration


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


def _in_memory_tracer():
    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider.get_tracer("test"), exporter


def test_export_emits_span_with_redacted_payload():
    tracer, sink = _in_memory_tracer()
    exp = OtelTraceExporter(tracer=tracer)

    ok = exp.export(
        _envelope(),
        {"customer_email": "a@b.com", "note": "hello"},
        span_name="agent.run",
    )
    assert ok is True
    spans = sink.get_finished_spans()
    assert len(spans) == 1
    attrs = spans[0].attributes
    assert attrs["langsmith.metadata.tenant_id"] == "tenant-1"
    assert attrs["langsmith.metadata.run_id"] == "run-1"
    assert attrs["langsmith.metadata.event_seq"] == "1"
    assert attrs["langsmith.metadata.event_name"] == "trace.persist"
    assert attrs["langsmith.metadata.graph_version"] == "graph-v1"
    payload = json.loads(attrs["payload.redacted"])
    assert payload["customer_email"] == "[REDACTED]"  # PII redaction 유지
    assert payload["note"] == "hello"


def test_export_links_valid_traceparent_context():
    tracer, sink = _in_memory_tracer()
    exp = OtelTraceExporter(tracer=tracer)
    traceparent = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"

    assert exp.export(_envelope(traceparent=traceparent), {"note": "hello"}) is True

    span = sink.get_finished_spans()[0]
    assert span.context.trace_id == int("4bf92f3577b34da6a3ce929d0e0e4736", 16)
    assert span.parent is not None
    assert span.parent.span_id == int("00f067aa0ba902b7", 16)


def test_trace_off_is_noop():
    tracer, sink = _in_memory_tracer()
    exp = OtelTraceExporter(tracer=tracer)
    ok = exp.export(_envelope(trace_policy_ref="trace-off-v1"), {"x": 1})
    assert ok is False
    assert sink.get_finished_spans() == ()


def test_tenant_optout_is_noop():
    tracer, sink = _in_memory_tracer()
    exp = OtelTraceExporter(tracer=tracer)
    ok = exp.export(_envelope(), {"x": 1}, tenant_trace_enabled=False)
    assert ok is False
    assert sink.get_finished_spans() == ()


def test_no_tracer_is_noop():
    exp = OtelTraceExporter(tracer=None)  # endpoint 미설정 시 composition이 주입
    assert exp.export(_envelope(), {"x": 1}) is False


def test_composition_default_is_noop_without_endpoint(monkeypatch):
    """OTEL_EXPORTER_OTLP_ENDPOINT 미설정이면 composition이 no-op exporter 반환."""
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    from src.infrastructure.composition import build_trace_exporter

    exp = build_trace_exporter()
    assert exp.export(_envelope(), {"x": 1}) is False


# ── PLAN_38 otel-flush: span drain(force_flush/shutdown) ──


def test_force_flush_and_shutdown_delegate_to_provider():
    calls = {"flush": 0, "shutdown": 0}

    class _FakeProvider:
        def force_flush(self, timeout_millis: int = 30000) -> bool:
            calls["flush"] += 1
            return True

        def shutdown(self) -> None:
            calls["shutdown"] += 1

    exp = OtelTraceExporter(tracer=None, provider=_FakeProvider())
    assert exp.force_flush() is True
    exp.shutdown()
    assert calls == {"flush": 1, "shutdown": 1}


def test_force_flush_shutdown_noop_without_provider():
    exp = OtelTraceExporter(tracer=None)  # provider=None → 안전한 no-op
    assert exp.force_flush() is False
    exp.shutdown()  # 예외 없음
