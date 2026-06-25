"""LangSmithTracer — env-gated run 기록(최소 메타·PII 제외) (PLAN_29 · IMPL_TRAJECTORY D2).

LANGSMITH_TRACING off면 클라이언트 호출 0(기본 안전). on이면 run_id/tenant/capability 최소 메타만
기록(payload/PII 제외). 실 전송은 운영 project 콘솔 셋업 후(사람) — 여기선 fake client로 계약 검증.
"""

import pytest
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.infrastructure.observability.langsmith_tracer import LangSmithTracer

pytestmark = pytest.mark.integration


class _FakeClient:
    def __init__(self):
        self.calls: list[dict] = []

    def create_run(self, **kwargs):
        self.calls.append(kwargs)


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
    assert client.calls == []  # off → 호출 0


def test_run_metadata_minimal_no_pii():
    client = _FakeClient()
    tracer = LangSmithTracer(client=client, enabled=True)
    assert tracer.record_run(_envelope()) is True
    assert len(client.calls) == 1
    meta = client.calls[0]
    # 최소 식별 메타만 — payload/PII 미포함.
    assert meta["run_id"] == "run-1"
    extra = meta.get("extra", {})
    assert extra.get("tenant_id") == "tenant-1"
    assert extra.get("capability") == "manual_check"
    flat = str(meta)
    assert "payload-1" not in flat and "@" not in flat  # payload_ref/PII 미노출


def test_no_client_is_noop():
    tracer = LangSmithTracer(client=None, enabled=True)
    assert tracer.record_run(_envelope()) is False


def test_composition_default_is_disabled(monkeypatch):
    """LANGSMITH_TRACING 미설정이면 composition이 비활성 tracer 반환(호출 0)."""
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    from src.infrastructure.composition import build_langsmith_tracer

    tracer = build_langsmith_tracer(client=_FakeClient())
    assert tracer.record_run(_envelope()) is False
