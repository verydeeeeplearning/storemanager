"""런타임 봉투가 sink 독립 투영 입력으로 옮겨질 때의 인과 참조 (PLAN_71 P71-C04).

확인하는 불변식은 다음과 같습니다.
- 자식 span 의 `parent_event_ref` 는 같은 run 의 root span 의 `source_event_ref` 와 같습니다.
- 같은 run 을 다시 구성(재시도, resume)해도 모든 ref 가 같습니다.
- 서로 다른 run 의 ref 는 겹치지 않습니다.
- 투영 결과에 `actor_id`, 금액, 원본 id 가 없고, 비용은 `cost_ref` 로만 이어집니다.
"""

from __future__ import annotations

import dataclasses
from dataclasses import replace
from typing import Any

import pytest
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.domain.services.trace_causal_source import projection_source_from_envelope
from src.domain.services.trace_projection import (
    TRACE_SINK_LANGSMITH,
    TraceRouteBindingV1,
    find_egress_leaks,
    project_trace_event,
)
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    RuntimeTracePublisher,
    TrajectoryAppendResult,
)

from test.builders import make_run_context

pytestmark = pytest.mark.security

ACTOR = "actor-secret-123"
EVENTS = (
    ("agent.run", "agent:run:run-x:start", {}),
    ("privacy.policy_decision", "model:req-1:privacy", {}),
    ("model.turn", "model:req-1:turn", {"cost_ref": "model-budget:req-1"}),
    ("guardrail.block", "model:req-1:rejected", {}),
    ("trace.persist", "agent:run:run-x:persist", {}),
)


class _Store:
    def __init__(self) -> None:
        self.envelopes: list[ObservabilityEnvelope] = []

    def register_baseline(self, **_values: object) -> None:
        return None

    def append_next(self, envelope, *_a, **_kw):  # type: ignore[no-untyped-def]
        self.envelopes.append(envelope)
        return TrajectoryAppendResult("event:1", True), envelope

    def append_many(self, envelopes, *a, **kw):  # type: ignore[no-untyped-def]
        return [self.append_next(envelope, *a, **kw) for envelope in envelopes]


class _NoSink:
    def export(self, *_a: object, **_kw: object) -> bool:
        return False


def _envelopes(run_id: str = "run-x") -> list[ObservabilityEnvelope]:
    store = _Store()
    tracer = ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(trajectory_store=store, otel_exporter=_NoSink()),
        trajectory_store=store,
        run_store=object(),
        conn_factory=lambda: None,
    )
    ctx = make_run_context(run_id=run_id)
    ctx = replace(
        ctx,
        identity=replace(ctx.identity, actor_id=ACTOR, trace_id=f"trace:{run_id}"),
        policy=replace(
            ctx.policy,
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref="trace-redacted-v1",
        ),
    )
    for name, key, kwargs in EVENTS:
        tracer.record(ctx, name, key.replace("run-x", run_id), **kwargs)
    return store.envelopes


def _binding() -> TraceRouteBindingV1:
    return TraceRouteBindingV1(
        operation_ref="operation:op-1",
        sink=TRACE_SINK_LANGSMITH,
        endpoint_ref="endpoint:ls-isolated",
        workspace_ref="workspace:storeos-eval",
        project_ref="project:storeos-isolated",
        credential_ref="credential:ls-isolated-key",
        projection_policy_ref="lsproj-prod-refs-v1",
        created_at="2026-10-10T00:00:00Z",
        retention_policy_ref="ls-retention-short-v1",
    )


def _projected(envelopes: list[ObservabilityEnvelope]) -> list[Any]:
    results = [
        project_trace_event(projection_source_from_envelope(envelope), _binding())
        for envelope in envelopes
    ]
    assert all(result.projection is not None for result in results), [
        result.blocked_reasons for result in results
    ]
    return [result.projection for result in results]


def test_children_point_at_the_real_root_by_ref() -> None:
    projections = _projected(_envelopes())

    root, *children = projections
    assert "parent_event_ref" not in root.metadata
    assert children and all(
        child.metadata["parent_event_ref"] == root.source_event_ref for child in children
    )
    assert len({p.metadata["trace_ref"] for p in projections}) == 1
    assert len({p.source_event_ref for p in projections}) == len(projections)


def test_rebuilding_the_same_run_gives_the_same_refs() -> None:
    first = [dataclasses.asdict(p) for p in _projected(_envelopes())]
    second = [dataclasses.asdict(p) for p in _projected(_envelopes())]

    keep = ("source_event_ref", "execution_binding_ref", "metadata")
    assert [{k: p[k] for k in keep} for p in first] == [{k: p[k] for k in keep} for p in second]


def test_different_runs_never_share_a_ref() -> None:
    one = {p.source_event_ref for p in _projected(_envelopes("run-a"))}
    two = {p.source_event_ref for p in _projected(_envelopes("run-b"))}
    assert one.isdisjoint(two)


def test_no_actor_amount_or_raw_id_leaves_and_cost_is_a_ref() -> None:
    envelopes = _envelopes()
    projections = _projected(envelopes)

    flat = [dataclasses.asdict(p) for p in projections]
    assert find_egress_leaks(flat, canaries=(ACTOR,)) == ()
    encoded = repr(flat)
    assert ACTOR not in encoded
    assert f"'{envelopes[0].trace_id}'" not in encoded, "원본 trace id 가 값으로 나갔다"
    assert f"'{envelopes[0].span_id}'" not in encoded, "원본 span id 가 값으로 나갔다"
    turn = next(p for p in projections if p.name == "model.turn")
    assert turn.usage_refs == ("model-budget:req-1",)
    assert turn.run_type == "llm"
    assert not any("cost_krw" in repr(p) or "tokens" in repr(p) for p in flat)
    block = next(p for p in projections if p.name == "guardrail.block")
    assert block.safe_error_code == "guardrail.block"
