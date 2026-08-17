"""토큰·비용·지연이 Langfuse 에 보이는가 (PLAN_51 Phase 7 · SC-2).

## 🔒 봉투 필드를 늘리지 않는다 — 투영 인자로 받는다

원안은 `ObservabilityEnvelope` 에 필드를 추가하려 했다. `PLAN_29:433` 이 그것을 금지한다:

> envelope 필드 정의 자체 = ports(35필드 SSOT); 본 매핑은 투영일 뿐 **필드 추가/변경을 하지
> 않는다**

그래서 `to_langfuse_otlp_attributes(envelope, *, usage=None)` — **투영 인자**다. `ModelUsage` 는
이미 도메인 포트이고 이 모듈이 이미 import 하고 있어 새 의존도 없다.

## 합계는 `agent.run` 이 소유한다

`SPEC:1288` 이 `agent.run` 에 total latency/tokens/cost 를 **MUST** 로 요구한다. 그래서
원안의 *"`model.turn` 에만 붙인다"* 는 불완전했다 — 그리고 그 요구가 이미 MUST 이므로
D-1(사람 결정)은 애초에 열린 결정이 아니었다.

## 값이 없을 때 0 을 만들지 않는다

토큰을 모르는 span 에 `0` 을 실으면 대시보드가 *"토큰 0개로 답했다"* 로 읽는다. 미지와 0 은
다르다 — 없으면 **속성을 넣지 않는다**.
"""

from __future__ import annotations

import pytest
from src.domain.interfaces.ports import ModelUsage, ObservabilityEnvelope
from src.domain.services.observability import to_langfuse_otlp_attributes

USAGE: ModelUsage = {
    "input_tokens": 1200,
    "output_tokens": 340,
    "model_name": "deepseek-chat",
    "latency_ms": 872,
    "estimated_cost_krw": 47,
}


def _envelope(**overrides: object) -> ObservabilityEnvelope:
    base = dict(
        trace_id="tr1",
        span_id="span-1",
        parent_span_id=None,
        traceparent=None,
        run_id="run-1",
        session_id="s1",
        tenant_id="tenant-1",
        store_id=None,
        actor_id="actor-1",
        actor_role="owner",
        capability="mon03",
        event_seq=1,
        event_name="model.turn",
        span_kind="model.turn",
        started_at="2026-08-17T00:00:00Z",
        ended_at=None,
        service_name="store-os",
        service_version="v1",
        deployment_env="test",
        graph_version="g1",
        prompt_version="p1",
        agent_version="a1",
        model_name="deepseek-chat",
        tool_registry_version="tr1",
        model_policy_version="mp1",
        policy_snapshot_hash="h1",
        data_class="internal",
        redaction_profile="default",
        redaction_policy_ref="redact-contact-v1",
        trace_policy_ref="trace-redacted-v1",
        retention_class="trace_standard",
        payload_ref=None,
        payload_ref_acl=None,
        cost_ref="model-budget:req-1",
        eval_ref=None,
    )
    base.update(overrides)
    return ObservabilityEnvelope(**base)  # type: ignore[arg-type]


def test_usage_is_projected_when_supplied() -> None:
    attrs = to_langfuse_otlp_attributes(_envelope(), usage=USAGE)

    assert attrs["storeos.usage.input_tokens"] == "1200"
    assert attrs["storeos.usage.output_tokens"] == "340"
    assert attrs["storeos.usage.latency_ms"] == "872"
    assert attrs["storeos.usage.cost_krw"] == "47"


def test_absent_usage_adds_no_attribute() -> None:
    """🔒 미지와 0 은 다르다 — `0` 을 실으면 "토큰 0개로 답했다" 로 읽힌다."""
    attrs = to_langfuse_otlp_attributes(_envelope())

    assert not [key for key in attrs if key.startswith("storeos.usage.")]


def test_the_envelope_field_set_is_unchanged() -> None:
    """`PLAN_29:433` — 이 매핑은 투영일 뿐 봉투 필드를 늘리지 않는다."""
    from dataclasses import fields

    names = {field.name for field in fields(ObservabilityEnvelope)}

    assert "usage" not in names
    assert not [name for name in names if "token" in name or "cost_krw" in name]


def test_actor_identity_still_never_leaves() -> None:
    """🔒 사용량을 추가하는 것이 필드 집합을 넓히는 구실이 되면 안 된다(SC-8 (a))."""
    attrs = to_langfuse_otlp_attributes(_envelope(), usage=USAGE)

    assert "storeos.actor_id" not in attrs
    assert "storeos.actor_role" not in attrs
    assert "langfuse.user.id" not in attrs
    assert "actor-1" not in str(attrs)


@pytest.mark.security
def test_no_attribute_value_carries_a_pii_pattern() -> None:
    """🚨 SC-8 (c) — 값 PII 스캔. D-7("ref 만 남기면 충분")이 이 검사를 신뢰 근거로 삼는다.

    키 집합만 보는 검사는 **기존 키의 값**으로 원문이 나가는 것을 통과시킨다. 그래서 값도 본다.
    """
    from src.domain.services.observability import _SENSITIVE_VALUE_PATTERNS

    attrs = to_langfuse_otlp_attributes(
        _envelope(payload_ref="sha256:" + "a" * 64, payload_ref_acl="tenant:read"), usage=USAGE
    )

    for key, value in attrs.items():
        for pattern in _SENSITIVE_VALUE_PATTERNS:
            assert not pattern.search(value), f"{key} 값에 PII 패턴: {value!r}"
