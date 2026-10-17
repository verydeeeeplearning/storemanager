"""run 단위 sink 라우터: 이중 전송 0, 진행 중 run 은 기존 sink, 복귀 (PLAN_71 P71-C08).

운영 추적기와 운영 발행기를 거쳐 만든 봉투를 라우터에 넣습니다. 한쪽은 실제 `OtelTraceExporter`
(메모리 span 수집기), 다른 쪽은 LangSmith sink(합성 전송 대역)입니다. 실제 수신은 확인하지 않습니다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from src.domain.services.trace_causal_source import event_ref, operation_ref
from src.infrastructure.observability.langsmith_sink import build_langsmith_span_sink
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.trace_route_binding import InMemoryTraceRoutePinStore
from src.infrastructure.observability.trace_sink_router import RoutedTraceSink
from src.infrastructure.observability.trace_sink_selection import TraceSinkPlan

from test.support.trace_sink_kit import FakeTransport, record_run, settings, tracer_for

SWITCH = datetime(2026, 10, 10, 12, 0, tzinfo=UTC)
BEFORE = (SWITCH - timedelta(minutes=5)).isoformat()
AFTER = (SWITCH + timedelta(minutes=5)).isoformat()


class Clock:
    """root 시작 시각을 영속 trajectory 대신 돌려주는 대역. 프로세스가 바뀌어도 같은 답이다."""

    def __init__(self, starts: dict[str, str]) -> None:
        self.starts = starts
        self.calls = 0

    def __call__(self, _tenant: str, run_id: str) -> str | None:
        self.calls += 1
        return self.starts.get(run_id)


def _plan(selected="langsmith", previous="langfuse", switch=SWITCH) -> TraceSinkPlan:
    return TraceSinkPlan(selected, selected, previous, switch)


def _rig(clock, *, selected="langsmith", previous="langfuse", pins=None, switch=SWITCH):
    spans = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(spans))
    langfuse_side = OtelTraceExporter(tracer=provider.get_tracer("t"), provider=provider)
    transport = FakeTransport()
    langsmith_side = build_langsmith_span_sink(settings(), worker=False, transport=transport)
    names = {"langfuse": langfuse_side, "langsmith": langsmith_side}
    router = RoutedTraceSink(
        sinks=names,
        plan=_plan(selected, previous, switch),
        root_started_at=clock,
        pins=pins,
    )
    return router, spans, transport, langsmith_side


def _destinations(store, spans, transport):
    """봉투마다 어느 sink 에 몇 번 도착했는지. Langfuse 는 span 속성, LangSmith 는 ref 로 센다."""
    langfuse = {}
    for span in spans.get_finished_spans():
        key = (span.attributes["storeos.run_id"], span.attributes["storeos.span_id"])
        langfuse[key] = langfuse.get(key, 0) + 1
    langsmith = {}
    for body in transport.bodies:
        ref = body["extra"]["metadata"]["source_event_ref"]
        langsmith[ref] = langsmith.get(ref, 0) + 1
    seen = {}
    for envelope in store.envelopes:
        a = langfuse.get((envelope.run_id, envelope.span_id), 0)
        b = langsmith.get(event_ref(envelope), 0)
        seen.setdefault(envelope.run_id, []).append((a, b))
    return seen


def test_every_run_goes_to_exactly_one_sink_and_every_span_arrives_once() -> None:
    clock = Clock(
        {"run-old-1": BEFORE, "run-old-2": BEFORE, "run-new-1": AFTER, "run-new-2": AFTER}
    )
    router, spans, transport, _ = _rig(clock)
    tracer, store = tracer_for(router)

    # 전환 직전과 직후에 시작한 run 이 번갈아 진행된다.
    for run in ("run-old-1", "run-new-1", "run-old-2", "run-new-2"):
        record_run(tracer, run)

    seen = _destinations(store, spans, transport)
    assert set(seen) == set(clock.starts)
    expected = {
        "run-old-1": "langfuse",
        "run-old-2": "langfuse",
        "run-new-1": "langsmith",
        "run-new-2": "langsmith",
    }
    for run, per_span in seen.items():
        assert all((a, b) in {(1, 0), (0, 1)} for a, b in per_span), (
            f"{run}: 한 span 이 0번 또는 두 번 도착했다 {per_span}"
        )
        assert _sinks_of(per_span) == {expected[run]}, f"{run} 이 기대한 sink 하나로만 가지 않았다"
    assert router.stats()["refused"] == {}


def _sinks_of(per_span):
    return {"langfuse" if a else "langsmith" for a, b in per_span if a or b}


def test_a_restart_in_the_middle_of_a_run_keeps_the_original_sink() -> None:
    """프로세스 메모(`memo`, pin)가 사라져도 영속 root 시각이 같은 답을 준다."""
    clock = Clock({"run-old": BEFORE, "run-new": AFTER})
    first, spans, transport, _ = _rig(clock)
    tracer, store = tracer_for(first)
    record_run(tracer, "run-old", events=_head())
    record_run(tracer, "run-new", events=_head())

    # 다른 프로세스: 메모, pin, 계층 캐시가 모두 비어 있다.
    # 같은 시험 sink 두 개를 재사용해 도착지만 본다.
    second = RoutedTraceSink(
        sinks=first._sinks,
        plan=_plan(),
        root_started_at=clock,  # noqa: SLF001
    )
    tracer2, store2 = tracer_for(second, store)
    record_run(tracer2, "run-old", events=_tail())
    record_run(tracer2, "run-new", events=_tail())

    seen = _destinations(store, spans, transport)
    old = {(a, b) for a, b in seen["run-old"]}
    new = {(a, b) for a, b in seen["run-new"]}
    assert old == {(1, 0)}, "진행 중 run 은 재시작 뒤에도 기존 sink(langfuse)에서 끝나야 한다"
    assert new == {(0, 1)}
    assert store2 is store


def _head():
    from test.support.trace_sink_kit import EVENTS

    return EVENTS[:2]


def _tail():
    from test.support.trace_sink_kit import EVENTS

    return EVENTS[2:]


def test_rollback_applies_to_new_runs_only() -> None:
    """복귀: 선택과 이전을 맞바꾸고 시각을 새로 둔다. 복귀 전 접수 run 은 LangSmith 에서 끝난다."""
    clock = Clock({"run-ls": BEFORE, "run-back": AFTER})
    router, spans, transport, _ = _rig(clock, selected="langfuse", previous="langsmith")
    tracer, store = tracer_for(router)

    record_run(tracer, "run-ls")
    record_run(tracer, "run-back")

    seen = _destinations(store, spans, transport)
    assert {(a, b) for a, b in seen["run-ls"]} == {(0, 1)}
    assert {(a, b) for a, b in seen["run-back"]} == {(1, 0)}


def test_an_unknowable_route_sends_nothing_anywhere() -> None:
    clock = Clock({})  # 영속 시각을 못 읽는다
    router, spans, transport, _ = _rig(clock)
    tracer, store = tracer_for(router)

    record_run(tracer, "run-lost", events=_tail())  # root 이벤트가 없다

    assert transport.requests == [] and spans.get_finished_spans() == ()
    assert router.stats()["refused"] == {"route_unresolved": len(store.envelopes)}


def test_a_failing_clock_falls_back_to_the_root_event_time_only_for_the_root() -> None:
    def broken(_t: str, _r: str) -> str | None:
        raise RuntimeError("db down")

    # 전환 시각이 한참 전이라 지금 시작한 root 는 선택된 sink(langsmith)로 간다.
    router, spans, transport, _ = _rig(broken, switch=datetime(2020, 1, 1, tzinfo=UTC))
    tracer, store = tracer_for(router)

    record_run(tracer, "run-x")

    assert len(transport.bodies) == 4 and spans.get_finished_spans() == ()


def test_the_pin_refuses_a_second_sink_for_the_same_operation() -> None:
    """라우팅 결함으로 같은 run 이 다른 sink 로 가려 해도 구조적으로 막힌다."""
    pins = InMemoryTraceRoutePinStore()
    clock = Clock({"run-x": AFTER})
    router, spans, transport, _ = _rig(clock, pins=pins)
    tracer, store = tracer_for(router)
    record_run(tracer, "run-x", events=_head())
    first_envelope = store.envelopes[0]
    assert pins.claim(operation_ref(first_envelope), "langfuse", "sink:langfuse").ok is False

    # 같은 operation 의 라우팅이 뒤집힌 것처럼,
    # 이미 langsmith 로 고정된 run 을 langfuse 로 보내 본다.
    clock.starts["run-x"] = BEFORE
    router._memo.clear()  # noqa: SLF001
    sent = router.export(store.envelopes[0], None)

    assert sent is False
    assert router.stats()["refused"] == {"sink_conflict": 1}
    assert spans.get_finished_spans() == ()


def test_counts_flush_and_shutdown_reach_the_right_sinks() -> None:
    clock = Clock({"run-new": AFTER})
    router, _spans, transport, langsmith = _rig(clock)
    tracer, _ = tracer_for(router)
    record_run(tracer, "run-new")

    assert router.export_counts.succeeded == len(transport.bodies) == 4
    assert router.export_counts is not None
    assert router.force_flush(1000) is True
    router.shutdown()
    assert langsmith.stats().failed == 0


def test_a_plan_without_a_switch_is_not_a_router_job() -> None:
    with pytest.raises(ValueError):
        RoutedTraceSink(
            sinks={"langfuse": object(), "langsmith": object()},
            plan=TraceSinkPlan("langsmith", "langsmith"),
        )
