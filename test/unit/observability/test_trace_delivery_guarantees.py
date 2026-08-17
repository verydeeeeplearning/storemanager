"""관측 배달 보증 3종 — 검토가 "누락 RED"로 승격을 요구한 항목 (PLAN_51 §10.9).

세 가지는 전부 **초록인 채로 깨질 수 있는** 성질을 가진다. 그래서 각 테스트에 양성 대조를
같이 둔다 — 대조가 없으면 "지금 통과한다"가 "앞으로도 지킨다"를 뜻하지 않는다.

| # | 보증 | 깨지는 방식 |
|---|---|---|
| 1 | 재개 후 traceparent 연속성 | root span 파생이 **메모리 상태**가 되면 새 프로세스가 새 root |
| 2 | SIGTERM drain 유실 0 | `BatchSpanProcessor` 버퍼는 flush 없이 죽으면 **조용히** 사라진다 |
| 3 | export 정확히 1회 | 멱등 재발화가 `created=False` 를 무시하면 트레이스가 **복제**된다 |

세 뮤테이션(root span 비결정론화 · `force_flush` no-op 화 · `created` 검사 제거)을 실제로
넣어 각각 해당 테스트만 빨개지는 것을 확인했다 — 통과하는 테스트는 그 자체로 증거가 아니다.
"""

from __future__ import annotations

from dataclasses import replace

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.pinned_ids import PinnedIdGenerator
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    RuntimeTracePublisher,
    TrajectoryAppendResult,
)

from test.builders import make_run_context

RUN_ID = "run-delivery"


class _Store:
    """항상 새 이벤트로 받아들이는 저장소."""

    def register_baseline(self, **_v: object) -> None:
        return None

    def append_next(self, envelope, *_a, **_kw):  # type: ignore[no-untyped-def]
        return TrajectoryAppendResult("event:1", True), envelope

    def append_many(self, envelopes, *a, **kw):  # type: ignore[no-untyped-def]
        """배치 경로(PLAN_51 §10.9). 대역이 이것을 빼먹으면 배치 발화가 AttributeError 로 죽는다."""
        return [self.append_next(envelope, *a, **kw) for envelope in envelopes]


class _IdempotentStore:
    """같은 logical key 를 두 번째부터 `created=False` 로 돌려준다 — 실 DB 의 멱등 계약."""

    def __init__(self) -> None:
        self.seen: set[str] = set()

    def register_baseline(self, **_v: object) -> None:
        return None

    def append_next(self, envelope, *_a, **_kw):  # type: ignore[no-untyped-def]
        key = f"{envelope.run_id}:{envelope.span_id}"
        created = key not in self.seen
        self.seen.add(key)
        return TrajectoryAppendResult("event:1", created), envelope

    def append_many(self, envelopes, *a, **kw):  # type: ignore[no-untyped-def]
        """배치 경로(PLAN_51 §10.9). 대역이 이것을 빼먹으면 배치 발화가 AttributeError 로 죽는다."""
        return [self.append_next(envelope, *a, **kw) for envelope in envelopes]


def _ctx(run_id: str = RUN_ID):  # type: ignore[no-untyped-def]
    ctx = make_run_context(run_id=run_id)
    return replace(
        ctx,
        identity=replace(ctx.identity, trace_id=f"trace:{run_id}"),
        policy=replace(
            ctx.policy,
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref="trace-redacted-v1",
        ),
    )


def _tracer(exporter, store=None):  # type: ignore[no-untyped-def]
    backing = store or _Store()
    return ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(trajectory_store=backing, otel_exporter=exporter),
        trajectory_store=backing,
        run_store=object(),
        conn_factory=lambda: None,
    )


def _simple_sink():  # type: ignore[no-untyped-def]
    ids = PinnedIdGenerator()
    provider = TracerProvider(id_generator=ids)
    exported = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exported))
    return OtelTraceExporter(tracer=provider.get_tracer("t"), provider=provider, ids=ids), exported


# ─────────────────────────── 1. 재개 후 traceparent 연속성 ───────────────────────────


def test_a_resumed_tick_keeps_the_same_trace_and_root() -> None:
    """🔑 새 프로세스가 `agent.run` 을 **다시 내지 않고** 이어 붙여도 같은 계층이어야 한다.

    크로스-tick resume 이 정확히 그 모양이다: tick A 가 시작·모델 턴을 남기고 죽고, tick B 가
    같은 run 을 이어받아 종결만 남긴다. B 에는 root span 을 발화한 기억이 없다.

    지금은 `root_span = self._span_id(identity, "run:start")` 로 **identity 에서 결정론적**
    파생이라 안전하다. 그것이 메모리 상태(예: 최근 발화한 span 캐시)로 바뀌면 B 는 부모를
    찾지 못해 **무음 새 root** 를 만든다 — 예외가 아니라 형제 N개로 나타난다.
    """
    # tick A — 완전히 독립된 provider/tracer
    sink_a, exported_a = _simple_sink()
    tracer_a = _tracer(sink_a)
    ctx = _ctx()
    tracer_a.record(ctx, "agent.run", "run:start")
    tracer_a.record(ctx, "model.turn", "model:1", cost_ref="model-budget:req-1")

    # tick B — 새 프로세스를 모사한다. `agent.run` 을 내지 않는다.
    sink_b, exported_b = _simple_sink()
    tracer_b = _tracer(sink_b)
    tracer_b.record(ctx, "trace.persist", "persist:1")

    spans_a = list(exported_a.get_finished_spans())
    spans_b = list(exported_b.get_finished_spans())
    root_a = next(span for span in spans_a if span.parent is None)
    persist = spans_b[0]

    assert persist.context.trace_id == root_a.context.trace_id, "재개 후 trace 가 갈라졌다"
    assert persist.parent is not None, "재개 span 이 새 root 가 됐다 — 계층이 끊겼다"
    assert persist.parent.span_id == root_a.context.span_id, (
        "재개 span 이 다른 부모를 가리킨다 — root 파생이 결정론적이지 않다"
    )


def test_the_root_of_a_different_run_is_a_different_trace() -> None:
    """양성 대조 — 위 단언이 "모든 span 이 한 trace" 라서 통과하는 것이 아님을 보인다."""
    sink, exported = _simple_sink()
    tracer = _tracer(sink)
    tracer.record(_ctx("run-a"), "agent.run", "run:start")
    tracer.record(_ctx("run-b"), "agent.run", "run:start")

    trace_ids = {span.context.trace_id for span in exported.get_finished_spans()}

    assert len(trace_ids) == 2, "다른 run 이 같은 trace 로 합쳐졌다"


# ─────────────────────────── 2. SIGTERM drain 유실 0 ───────────────────────────


def test_drain_flushes_buffered_spans_that_would_otherwise_be_lost() -> None:
    """🚨 `BatchSpanProcessor` 버퍼는 flush 없이 죽으면 **조용히** 사라진다.

    양성 대조가 이 테스트의 본체다: flush **전에** 도착 수가 발화 수보다 적어야 한다.
    그렇지 않으면(예: `SimpleSpanProcessor` 를 쓰면) 이 테스트는 drain 을 지우고도 통과한다.
    """
    ids = PinnedIdGenerator()
    provider = TracerProvider(id_generator=ids)
    exported = InMemorySpanExporter()
    # schedule_delay 를 길게 잡아 버퍼에 머무르게 한다 — scale-to-zero 상황의 모사다.
    provider.add_span_processor(
        BatchSpanProcessor(exported, schedule_delay_millis=600_000, max_queue_size=2048)
    )
    sink = OtelTraceExporter(tracer=provider.get_tracer("t"), provider=provider, ids=ids)
    tracer = _tracer(sink)
    ctx = _ctx("run-drain")

    tracer.record(ctx, "agent.run", "run:start")
    for index in range(5):
        tracer.record(ctx, "agent.step", f"step:{index}")

    buffered = len(exported.get_finished_spans())
    assert buffered < 6, (
        f"flush 전에 이미 {buffered}건이 도착했다 — 버퍼링이 없으므로 이 테스트는 공허하다"
    )

    assert sink.force_flush() is True

    assert len(exported.get_finished_spans()) == 6, "drain 이 버퍼된 span 을 흘렸다"


def test_force_flush_without_a_provider_is_a_no_op_not_a_crash() -> None:
    """drain 은 어떤 실패에도 종료를 막지 않는다 — provider 미주입이면 조용히 False."""
    assert OtelTraceExporter(tracer=None).force_flush() is False


# ─────────────────────────── 3. export 정확히 1회 ───────────────────────────


def test_a_replayed_event_is_exported_exactly_once() -> None:
    """멱등 재발화가 트레이스를 **복제하지 않는다.**

    tick 재시도·크로스-tick resume 이 같은 logical key 를 다시 발화한다. DB 는 그것을
    `created=False` 로 돌려주고, 그때 export 를 또 하면 대시보드에 같은 span 이 두 개 앉는다
    (id 가 결정론적이라 **덮어쓰기가 아니라 중복 도착**이다).
    """
    sink, exported = _simple_sink()
    store = _IdempotentStore()
    tracer = _tracer(sink, store)
    ctx = _ctx("run-idempotent")

    first = tracer.record(ctx, "agent.run", "run:start")
    second = tracer.record(ctx, "agent.run", "run:start")

    assert first.created is True
    assert second.created is False, "저장소 대역이 멱등 계약을 재현하지 못했다"
    assert len(exported.get_finished_spans()) == 1, "재발화가 span 을 복제했다"


def test_two_distinct_events_are_both_exported() -> None:
    """양성 대조 — 위 단언이 "export 가 아예 안 된다" 로 통과하는 것이 아님을 보인다."""
    sink, exported = _simple_sink()
    tracer = _tracer(sink, _IdempotentStore())
    ctx = _ctx("run-idempotent-2")

    tracer.record(ctx, "agent.run", "run:start")
    tracer.record(ctx, "agent.step", "step:1")

    assert len(exported.get_finished_spans()) == 2
