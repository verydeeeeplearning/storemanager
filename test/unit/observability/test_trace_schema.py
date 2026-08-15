"""Trace schema contract for PLAN_29."""

import pytest
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.domain.services.observability import (
    REQUIRED_SPAN_NAMES,
    has_model_trace_event_order,
    to_langfuse_otlp_attributes,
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
        event_name="model.turn",
        span_kind="model",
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


def test_trace_span_schema_requires_identity_policy_and_redaction_refs():
    assert set(REQUIRED_SPAN_NAMES) == {
        "agent.run",
        "agent.step",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "tool.call",
        "approval.gate",
        "driver.call",
        "outbox.dispatch",
        "eval.sample_decision",
        "eval.sample",
        "guardrail.block",
        "trace.persist",
    }
    assert has_model_trace_event_order(
        [
            "agent.run",
            "privacy.policy_decision",
            "redaction.apply",
            "model.turn",
            "output.sanitize",
            "eval.sample_decision",
            "trace.persist",
        ]
    )
    assert not has_model_trace_event_order(
        [
            "privacy.policy_decision",
            "model.turn",
            "redaction.apply",
            "trace.persist",
        ]
    )

    attrs = to_langfuse_otlp_attributes(_envelope())
    # 🔑 `langfuse.session.id`는 sink가 **읽어서 매핑하는** 이름이다. 다른 이름이면
    #    Langfuse가 세션을 묶지 못하고 `sessionId: null`이 된다(실측 2026-08-15).
    assert attrs["langfuse.session.id"] == "session-1"
    assert attrs["storeos.span.kind"] == "model"
    assert attrs["storeos.tenant_id"] == "tenant-1"
    assert attrs["storeos.policy_snapshot_hash"] == "policy-hash"
    assert attrs["storeos.redaction_policy_ref"] == "redact-none-metadata-v1"
    assert attrs["storeos.trace_policy_ref"] == "trace-telemetry-v1"
    assert "session_id" not in attrs
    assert "thread_id" not in attrs

    # 🔒 싱크를 바꾸는 것이 내보내는 정보를 넓히는 구실이 되면 안 된다. `actor_id`·
    #    `actor_role`은 이전에도 나가지 않았고 지금도 나가지 않는다. Langfuse가
    #    `langfuse.user.id`를 읽지만 **우리는 주지 않는다** — 사람 식별자를 관측 도구의
    #    1급 검색 필드로 만드는 것은 별도의 프라이버시 결정이다.
    assert "langfuse.user.id" not in attrs
    assert "user.id" not in attrs
    assert not [key for key, value in attrs.items() if value in {"actor-1", "owner"}], (
        "actor 신원이 트레이스 속성으로 새고 있습니다."
    )
    # 벤더 이름을 우리 필드 접두사로 쓰지 않는다 — 싱크를 바꾸면 이름이 거짓말이 된다.
    assert not [key for key in attrs if key.startswith("langsmith.")]
