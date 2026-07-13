"""LangSmithTracer privacy-gated run export."""

from uuid import UUID

import pytest
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.infrastructure.observability.langsmith_tracer import LangSmithTracer

pytestmark = pytest.mark.integration


class _FakeClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create_run(self, **kwargs: object) -> None:
        self.calls.append(dict(kwargs))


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


def test_tracing_off_no_calls():
    client = _FakeClient()
    tracer = LangSmithTracer(client=client, enabled=False)
    assert tracer.record_run(_envelope()) is False
    assert client.calls == []


def test_run_metadata_is_exported_through_redaction_gate():
    client = _FakeClient()
    tracer = LangSmithTracer(client=client, enabled=True)

    assert tracer.record_run(
        _envelope(), {"customer_email": "a@b.com", "note": "hello"}
    ) is True

    assert len(client.calls) == 1
    meta = client.calls[0]
    assert isinstance(meta["run_id"], UUID)
    assert meta["parent_run_id"] is None
    assert meta["name"] == "trace.persist"
    extra = meta["extra"]
    assert extra["langsmith.metadata.tenant_id"] == "tenant-1"
    assert extra["langsmith.metadata.capability"] == "manual_check"
    assert extra["langsmith.metadata.run_id"] == "run-1"
    assert extra["payload.redacted"] == {
        "customer_email": "[REDACTED]",
        "note": "hello",
    }
    assert "a@b.com" not in str(meta)


def test_each_runtime_span_has_a_distinct_idempotent_langsmith_run_id():
    client = _FakeClient()
    tracer = LangSmithTracer(client=client, enabled=True)

    first = _envelope(span_id="span-1")
    second = _envelope(span_id="span-2", parent_span_id="span-1", event_seq=2)
    tracer.record_run(first)
    tracer.record_run(second)

    assert client.calls[0]["run_id"] != client.calls[1]["run_id"]
    assert client.calls[1]["parent_run_id"] == client.calls[0]["run_id"]


def test_trace_policy_and_tenant_optout_are_noop_even_when_enabled():
    client = _FakeClient()
    tracer = LangSmithTracer(client=client, enabled=True)

    assert tracer.record_run(_envelope(trace_policy_ref="trace-off-v1"), {"x": 1}) is False
    assert tracer.record_run(_envelope(), {"x": 1}, tenant_trace_enabled=False) is False
    assert client.calls == []


def test_no_client_is_noop():
    tracer = LangSmithTracer(client=None, enabled=True)
    assert tracer.record_run(_envelope()) is False


def test_composition_default_is_disabled(monkeypatch):
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    from src.infrastructure.composition import build_langsmith_tracer

    tracer = build_langsmith_tracer(client=_FakeClient())
    assert tracer.record_run(_envelope()) is False
