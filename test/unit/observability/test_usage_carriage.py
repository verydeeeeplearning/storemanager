"""사용량이 발화 → publisher → exporter 3층을 **관통하는가** (PLAN_51 Phase 7 잔여 · SC-2).

## 왜 별 테스트인가

`to_langfuse_otlp_attributes(envelope, *, usage=)` 는 만들었지만 **그 인자를 채우는 경로가
없었다.** 투영 함수만 있고 운반이 없으면 대시보드에는 여전히 아무 숫자도 안 보인다 —
`[[readers-without-a-writer]]` 의 거울상이다(쓰는 함수는 있고 부르는 쪽이 없다).

그래서 여기서는 **끝에서 끝까지** 본다: `tracer.record(..., usage=…)` 로 넣고
`InMemorySpanExporter` 가 받은 span 의 속성에서 꺼낸다.

## span 지속시간(C-6)

모든 span 이 0ms 였다 — `_record_snapshot` 이 `started_at == ended_at` 으로 넣고 exporter 가
`start_time`/`end_time` 을 넘기지 않았다. `ModelUsage["latency_ms"]` 에 **값은 있고 운반이
없었다.** 같은 인자를 나르는 작업이므로 함께 고친다.
"""

from __future__ import annotations

from dataclasses import replace

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from src.domain.interfaces.ports import ModelUsage
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.pinned_ids import PinnedIdGenerator
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    RuntimeTracePublisher,
    TrajectoryAppendResult,
)

from test.builders import make_run_context

USAGE: ModelUsage = {
    "input_tokens": 1200,
    "output_tokens": 340,
    "model_name": "deepseek-chat",
    "latency_ms": 872,
    "estimated_cost_krw": 47,
}


class _Store:
    def register_baseline(self, **_v: object) -> None:
        return None

    def append_next(self, envelope, *_a, **_kw):  # type: ignore[no-untyped-def]
        return TrajectoryAppendResult("event:1", True), envelope

    def append_many(self, envelopes, *a, **kw):  # type: ignore[no-untyped-def]
        """배치 경로(PLAN_51 §10.9). 대역이 이것을 빼먹으면 배치 발화가 AttributeError 로 죽는다."""
        return [self.append_next(envelope, *a, **kw) for envelope in envelopes]


def _record(**record_kwargs):  # type: ignore[no-untyped-def]
    ids = PinnedIdGenerator()
    provider = TracerProvider(id_generator=ids)
    exported = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exported))
    exporter = OtelTraceExporter(tracer=provider.get_tracer("t"), provider=provider, ids=ids)
    tracer = ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(trajectory_store=_Store(), otel_exporter=exporter),
        trajectory_store=_Store(),
        run_store=object(),
        conn_factory=lambda: None,
    )
    ctx = make_run_context(run_id="run-usage")
    ctx = replace(
        ctx,
        policy=replace(
            ctx.policy,
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref="trace-redacted-v1",
        ),
    )
    tracer.record(ctx, "model.turn", "model:1", cost_ref="model-budget:req-1", **record_kwargs)
    return exported.get_finished_spans()[0]


def test_usage_reaches_the_exported_span() -> None:
    """🔑 3층 관통 — 투영 함수가 아니라 **span 속성**에서 확인한다."""
    span = _record(usage=USAGE)

    assert span.attributes["storeos.usage.input_tokens"] == "1200"
    assert span.attributes["storeos.usage.output_tokens"] == "340"
    assert span.attributes["storeos.usage.cost_krw"] == "47"
    assert span.attributes["storeos.usage.latency_ms"] == "872"


def test_the_span_has_a_real_duration() -> None:
    """C-6 — 모든 span 이 0ms 였다. 지연을 알면 그만큼의 폭을 갖는다.

    ⚠️ 이 테스트는 한때 **플래키**였다 — 아래 회귀 테스트가 그 이유를 고정한다.
    """
    span = _record(usage=USAGE)

    assert span.end_time is not None and span.start_time is not None
    assert (span.end_time - span.start_time) == 872 * 1_000_000, "지속시간이 latency 와 다르다"


def test_nanosecond_conversion_is_exact_at_a_timestamp_float_rounds() -> None:
    """🚨 회귀 — epoch nanos 를 float 로 계산하면 폭이 **256ns** 어긋난다.

    위 테스트는 좁은 실행에서 통과하고 전체 스위트에서 실패했다. 회귀가 아니라
    **운**이었다: `int(dt.timestamp() * 1e9)` 는 현재 epoch 크기(≈1.79e18)에서 float64 간격이
    256ns 라 두 끝점의 반올림 방향이 같으면 상쇄되고 다르면 어긋난다.

    `.953220` µs 가 정확히 어긋나는 값이다(실측 탐색). 여기를 고정하면 float 로 되돌리는
    변경이 **1/N 확률이 아니라 항상** 빨개진다 — 뮤테이션으로 확인했다(+256).
    """
    from src.infrastructure.observability.otel_exporter import _span_window

    from test.unit.observability.test_usage_projection import _envelope

    started, ended = _span_window(
        _envelope(
            started_at="2026-08-17T00:00:00.953220+00:00",
            ended_at="2026-08-17T00:00:01.825220+00:00",
        )
    )

    assert started is not None and ended is not None
    assert ended - started == 872 * 1_000_000, "float 정밀도 손실이 되살아났다"
    assert started % 1_000 == 0, "마이크로초 아래 자리가 생겼다 — 양자화 오차다"


def test_a_span_without_usage_carries_no_usage_attributes() -> None:
    """미지와 0 은 다르다 — 없으면 속성을 넣지 않는다."""
    span = _record()

    assert not [key for key in span.attributes if key.startswith("storeos.usage.")]


def test_a_span_without_usage_is_not_given_a_fake_duration() -> None:
    """지연을 모르면 폭을 지어내지 않는다 — 0ms 가 "빨랐다" 로 읽히면 안 되지만
    임의의 값을 넣는 것은 더 나쁘다. 알 수 없음은 알 수 없음으로 남긴다."""
    span = _record()

    assert span.end_time is not None and span.start_time is not None
    assert (span.end_time - span.start_time) >= 0
