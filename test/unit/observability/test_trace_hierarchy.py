"""한 run 이 **trace 1건·계층**으로 도착하는가 (PLAN_51 Phase 3 · SC-1).

## 이 파일이 보는 것

`storeos.trace_id`·`storeos.parent_span_id` 는 **문자열 속성**일 뿐이다. Langfuse(및 모든
OTLP 백엔드)는 **OTel span context** 로 trace 를 묶는다. 그래서 단언은 속성이 아니라
`span.context.trace_id` / `span.parent` 를 본다.

🔒 **"traceparent 가 실렸다" 는 단언으로는 부족하다.** 형식이 어긋나면 propagator 가 예외
없이 그것을 버리고 새 root 를 만든다 — 그러면 그 단언은 통과하고 계층은 없다. Phase 3S가
선택지 A에서 본 거짓 초록과 같은 형태다. 그래서 여기서는 **root 가 정확히 1개**이고
**자식 전부가 그 root 를 부모로** 갖는지를 본다.
"""

from __future__ import annotations

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from src.domain.services.observability import otel_span_hex, otel_trace_hex
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.pinned_ids import PinnedIdGenerator
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    RuntimeTracePublisher,
    TrajectoryAppendResult,
)

from test.builders import make_run_context

RUN_EVENTS = (
    ("agent.run", "run:start"),
    ("privacy.policy_decision", "privacy:1"),
    ("model.turn", "model:1"),
    ("trace.persist", "persist:1"),
)


class _Store:
    def register_baseline(self, **_values: object) -> None:
        return None

    def append_next(self, envelope, *_a, **_kw):  # type: ignore[no-untyped-def]
        return TrajectoryAppendResult("event:1", True), envelope

    def append_many(self, envelopes, *a, **kw):  # type: ignore[no-untyped-def]
        """배치 경로(PLAN_51 §10.9). 대역이 이것을 빼먹으면 배치 발화가 AttributeError 로 죽는다."""
        return [self.append_next(envelope, *a, **kw) for envelope in envelopes]


def _sink() -> tuple[OtelTraceExporter, InMemorySpanExporter]:
    ids = PinnedIdGenerator()
    provider = TracerProvider(id_generator=ids)
    exported = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exported))
    return OtelTraceExporter(tracer=provider.get_tracer("t"), provider=provider, ids=ids), exported


#: 운영 경로(`runtime.py`, `parts.py`, `manager_agent.py`)가 쓰는 실제 logical key 다.
#: 위 `RUN_EVENTS` 의 `run:start` 는 root 파생 식과 우연히 같아서 이 차이를 가렸다.
PRODUCTION_RUN_EVENTS = (
    ("agent.run", "agent:run:run-hierarchy:start"),
    ("agent.step", "agent:run:run-hierarchy:drive"),
    ("privacy.policy_decision", "model:req-1:privacy"),
    ("model.turn", "model:req-1:turn"),
    ("trace.persist", "agent:run:run-hierarchy:persist"),
)


def _record_run(run_events: tuple[tuple[str, str], ...] = RUN_EVENTS) -> list[object]:
    exporter, exported = _sink()
    tracer = ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(trajectory_store=_Store(), otel_exporter=exporter),
        trajectory_store=_Store(),
        run_store=object(),
        conn_factory=lambda: None,
    )
    from dataclasses import replace

    ctx = make_run_context(run_id="run-hierarchy")
    ctx = replace(
        ctx,
        policy=replace(
            ctx.policy,
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref="trace-redacted-v1",
        ),
    )
    for event_name, logical_key in run_events:
        kwargs = {"cost_ref": "model-budget:req-1"} if event_name == "model.turn" else {}
        tracer.record(ctx, event_name, logical_key, **kwargs)  # type: ignore[arg-type]
    return list(exported.get_finished_spans())


def test_one_run_becomes_one_trace_with_a_single_root() -> None:
    spans = _record_run()

    assert len(spans) == len(RUN_EVENTS), "발화한 span 이 전부 나가지 않았다"
    trace_ids = {span.context.trace_id for span in spans}
    roots = [span for span in spans if span.parent is None]
    children = [span for span in spans if span.parent is not None]

    assert len(trace_ids) == 1, f"trace 가 {len(trace_ids)}개로 흩어졌다"
    assert [root.name for root in roots] == ["agent.run"], f"root: {[r.name for r in roots]}"
    assert len(children) == len(RUN_EVENTS) - 1
    root_span_id = roots[0].context.span_id
    assert all(child.parent.span_id == root_span_id for child in children), (
        "자식이 존재하지 않는 부모를 가리킨다(dangling parent) — 계층이 아니라 형제다"
    )


def test_the_root_survives_the_production_logical_keys() -> None:
    """운영이 쓰는 logical key 로도 자식의 부모가 실제 root 다 (P71-C04).

    자식은 `run:start` 에서 파생한 root span id 를 부모로 가리킨다. `agent.run` 의 span id 가
    다른 key 에서 파생되면 모든 운영 trace 의 부모가 존재하지 않는 span 이 된다.
    """
    spans = _record_run(PRODUCTION_RUN_EVENTS)

    roots = [span for span in spans if span.parent is None]
    children = [span for span in spans if span.parent is not None]
    assert [root.name for root in roots] == ["agent.run"], [span.name for span in spans]
    assert len(children) == len(PRODUCTION_RUN_EVENTS) - 1
    assert all(child.parent.span_id == roots[0].context.span_id for child in children), (
        "자식이 존재하지 않는 부모를 가리킨다(dangling parent) — 계층이 아니라 형제다"
    )


def test_ids_are_our_deterministic_values_not_random() -> None:
    """재시도가 같은 span 을 다시 쓴다 — 그래야 멱등 발화가 트레이스를 복제하지 않는다."""
    first = _record_run()
    second = _record_run()

    assert [span.context.trace_id for span in first] == [span.context.trace_id for span in second]
    assert [span.context.span_id for span in first] == [span.context.span_id for span in second]

    root = next(span for span in first if span.parent is None)
    expected_trace = int(otel_trace_hex(root.attributes["storeos.trace_id"]), 16)
    expected_span = int(otel_span_hex(root.attributes["storeos.span_id"]), 16)

    assert root.context.trace_id == expected_trace
    assert root.context.span_id == expected_span


def test_without_a_generator_export_still_works() -> None:
    """pin 배선이 없으면 무작위로 떨어진다 — 이 기능은 **끄는 쪽으로 안전**해야 한다."""
    provider = TracerProvider()
    exported = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exported))
    exporter = OtelTraceExporter(tracer=provider.get_tracer("t"), provider=provider)

    tracer = ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(trajectory_store=_Store(), otel_exporter=exporter),
        trajectory_store=_Store(),
        run_store=object(),
        conn_factory=lambda: None,
    )
    from dataclasses import replace

    ctx = make_run_context(run_id="run-no-pin")
    ctx = replace(
        ctx,
        policy=replace(
            ctx.policy,
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref="trace-redacted-v1",
        ),
    )

    tracer.record(ctx, "agent.run", "run:start")

    assert len(exported.get_finished_spans()) == 1
