"""Token and cost budget observability."""

import pytest
from src.domain.interfaces.ports import ModelUsage, ObservabilityEnvelope, TokenBudget
from src.domain.services.model_pricing import estimate_cost_krw
from src.domain.services.observability import build_cost_budget_evidence

pytestmark = [pytest.mark.readiness]


def _envelope(run_id: str, tenant_id: str, feature: str) -> ObservabilityEnvelope:
    return ObservabilityEnvelope(
        trace_id=f"trace-{run_id}",
        span_id=f"span-{run_id}",
        parent_span_id=None,
        traceparent=f"00-trace-{run_id}-01",
        run_id=run_id,
        session_id="session-1",
        tenant_id=tenant_id,
        store_id="store-1",
        actor_id="actor-1",
        actor_role="owner",
        capability=feature,
        event_seq=1,
        event_name="model.turn",
        span_kind="llm",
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
        payload_ref=None,
        payload_ref_acl=None,
        cost_ref="cost-1",
        eval_ref=None,
    )


def test_token_budget_debits_parent_and_child_runs():
    usage_by_run = {
        "parent-run": ModelUsage(
            input_tokens=100,
            output_tokens=40,
            model_name="claude",
            latency_ms=120,
            estimated_cost_krw=150,
            usage_provenance="measured",
            usage_estimator_version="provider-reported",
        ),
        "child-run": ModelUsage(
            input_tokens=250,
            output_tokens=60,
            model_name="claude-haiku",
            latency_ms=80,
            estimated_cost_krw=225,
            usage_provenance="measured",
            usage_estimator_version="provider-reported",
        ),
    }
    envelopes_by_run = {
        "parent-run": _envelope("parent-run", "tenant-1", "manual_check"),
        "child-run": _envelope("child-run", "tenant-1", "manual_check"),
    }

    evidence = build_cost_budget_evidence(
        TokenBudget(
            max_input_tokens=500,
            max_output_tokens=120,
            max_cost_krw=300,
            warning_threshold_pct=80,
        ),
        usage_by_run,
        envelopes_by_run=envelopes_by_run,
        cost_estimator=lambda model, _input, _output: {
            "claude": 150,
            "claude-haiku": 225,
        }[model],
    )

    assert evidence["input_tokens"] == 350
    assert evidence["output_tokens"] == 100
    assert evidence["total_cost_krw"] == 375
    assert evidence["remaining_input_tokens"] == 150
    assert evidence["remaining_output_tokens"] == 20
    assert evidence["remaining_cost_krw"] == -75
    assert evidence["within_budget"] is False
    assert evidence["alerts"] == (
        {
            "endpoint": "/v1/platform/alerts/session-1",
            "attribute": "total_cost",
            "aggregation": "sum",
            "window_minutes": 60,
            "action": "webhook",
            "value": 375,
            "limit": 300,
        },
    )
    assert set(evidence["by_run"]) == {"parent-run", "child-run"}
    assert evidence["aggregation_dimensions"] == (
        "run_id",
        "tenant_id",
        "feature",
        "model",
    )
    assert evidence["dimension_rows"] == (
        {
            "run_id": "parent-run",
            "tenant_id": "tenant-1",
            "feature": "manual_check",
            "model": "claude",
            "input_tokens": 100,
            "output_tokens": 40,
            "total_cost_krw": 150,
            "budget_cap_krw": 300,
        },
        {
            "run_id": "child-run",
            "tenant_id": "tenant-1",
            "feature": "manual_check",
            "model": "claude-haiku",
            "input_tokens": 250,
            "output_tokens": 60,
            "total_cost_krw": 225,
            "budget_cap_krw": 300,
        },
    )


def test_cost_budget_aggregates_small_calls_by_model_before_rounding():
    usage_by_run = {
        f"run-{i}": ModelUsage(
            input_tokens=40,
            output_tokens=40,
            model_name="gpt-4o-mini",
            latency_ms=10,
            estimated_cost_krw=0,
            usage_provenance="measured",
            usage_estimator_version="provider-reported",
        )
        for i in range(50)
    }
    envelopes_by_run = {
        run_id: _envelope(run_id, "tenant-1", "manual_check") for run_id in usage_by_run
    }

    evidence = build_cost_budget_evidence(
        TokenBudget(max_input_tokens=10_000, max_output_tokens=10_000, max_cost_krw=1),
        usage_by_run,
        envelopes_by_run=envelopes_by_run,
        cost_estimator=estimate_cost_krw,
    )

    assert evidence["cost_aggregation"] == "tokens_by_model"
    assert evidence["total_cost_krw"] > 0
    assert evidence["within_budget"] is False
    assert (
        sum(row["total_cost_krw"] for row in evidence["dimension_rows"])
        == evidence["total_cost_krw"]
    )
    assert evidence["by_model"] == (
        {
            "model": "gpt-4o-mini",
            "input_tokens": 2000,
            "output_tokens": 2000,
            "total_cost_krw": evidence["total_cost_krw"],
        },
    )
