"""Metric dimension contract."""

import pytest
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.domain.services.observability import (
    METRIC_DIMENSION_KEYS,
    METRIC_FAMILY_DIMENSIONS,
    build_metric_dimensions,
)

pytestmark = [pytest.mark.readiness]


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
        event_name="tool.call",
        span_kind="tool",
        started_at="2026-06-24T00:00:00Z",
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
        trace_policy_ref="trace-telemetry-v1",
        retention_class="telemetry_short",
        payload_ref="payload-1",
        payload_ref_acl="tenant:tenant-1",
        cost_ref="cost-1",
        eval_ref="eval-1",
    )
    base.update(overrides)
    return ObservabilityEnvelope(**base)  # type: ignore[arg-type]


def test_metrics_include_run_tenant_model_tool_prompt_agent_and_feature_dimensions():
    dimensions = build_metric_dimensions(_envelope(), tool_name="okf.search")

    assert tuple(dimensions) == METRIC_DIMENSION_KEYS
    assert dimensions == {
        "run_id": "run-1",
        "tenant_id": "tenant-1",
        "model": "claude",
        "tool": "okf.search",
        "prompt": "prompt-v1",
        "agent": "agent-v1",
        "feature": "manual_check",
    }
    assert set(METRIC_FAMILY_DIMENSIONS) == {
        "latency",
        "reliability",
        "cost",
        "quality",
    }
    for required_dimensions in METRIC_FAMILY_DIMENSIONS.values():
        assert set(required_dimensions) <= set(dimensions)
