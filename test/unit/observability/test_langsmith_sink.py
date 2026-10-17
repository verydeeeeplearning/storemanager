"""LangSmith 운영 sink: 계층, 사용량, actor_id 0, 대기열 (PLAN_71 P71-C08).

운영 추적기(`ActiveRuntimeTracer`)와 운영 발행기(`RuntimeTracePublisher`)를 그대로 거쳐 봉투를
만들고, sink 는 합성 전송 대역에 연결합니다. 저장소만 메모리 대역입니다.
실제 LangSmith 수신은 확인하지 않습니다(라이브 확인 스크립트의 몫).
"""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from datetime import UTC, datetime

from src.infrastructure.observability.langsmith_sink import build_langsmith_span_sink

from test.support.trace_sink_kit import (
    ACTOR,
    API_KEY,
    USAGE,
    FakeTransport,
    record_run,
    settings,
    tracer_for,
)


def _sink(transport: FakeTransport, **kw):
    return build_langsmith_span_sink(settings(), worker=False, transport=transport, **kw)


def _drive(sink, run_id: str = "run-x", **kw):
    tracer, store = tracer_for(sink)
    record_run(tracer, run_id, **kw)
    return store


def _by_name(transport: FakeTransport) -> dict[str, dict]:
    return {b["name"]: b for b in transport.bodies}


def test_a_run_arrives_as_one_trace_with_a_real_hierarchy() -> None:
    transport = FakeTransport()
    store = _drive(_sink(transport))

    bodies = transport.bodies
    assert len(bodies) == len(store.envelopes) == 4
    root = bodies[0]
    assert root["name"] == "agent.run"
    assert root["trace_id"] == root["id"] and "parent_run_id" not in root
    assert root["dotted_order"].endswith(root["id"]) and "." not in root["dotted_order"]
    for child in bodies[1:]:
        assert child["trace_id"] == root["id"]
        assert child["parent_run_id"] == root["id"]
        assert child["dotted_order"].startswith(root["dotted_order"] + ".")
        assert child["dotted_order"].endswith(child["id"])
    assert len({b["id"] for b in bodies}) == 4


def test_a_child_never_starts_before_its_parent() -> None:
    transport = FakeTransport()
    _drive(_sink(transport))

    bodies = transport.bodies
    starts = [datetime.fromisoformat(b["start_time"]) for b in bodies]
    assert all(start >= starts[0] for start in starts[1:])


def test_usage_is_sent_as_tokens_only_and_cost_is_joined_by_ref() -> None:
    transport = FakeTransport()
    _drive(_sink(transport))

    turn = _by_name(transport)["model.turn"]
    usage = turn["extra"]["metadata"]["usage_metadata"]
    assert usage == {"input_tokens": 120, "output_tokens": 30, "total_tokens": 150}
    assert turn["extra"]["metadata"]["cost_ref"] == "model-budget:req-1"
    assert USAGE["estimated_cost_krw"] == 77
    assert not any(isinstance(value, int) and value == 77 for value in _all_numbers(turn)), (
        "KRW 원장 금액이 본문에 복사됐다"
    )
    assert "cost_krw" not in transport.raw and "total_cost" not in transport.raw
    others = [b for b in transport.bodies if b["name"] != "model.turn"]
    assert all("usage_metadata" not in b["extra"]["metadata"] for b in others), (
        "사용량은 model.turn 에만 있어야 부모 span 이 합계를 다시 싣지 않는다"
    )


def _all_numbers(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from _all_numbers(value)
    elif isinstance(node, list):
        for value in node:
            yield from _all_numbers(value)
    else:
        yield node


def test_actor_and_raw_ids_never_leave() -> None:
    transport = FakeTransport()
    store = _drive(_sink(transport))

    raw = transport.raw
    assert ACTOR not in raw and "actor" not in raw.lower()
    assert API_KEY not in raw
    for envelope in store.envelopes:
        assert envelope.run_id not in raw and envelope.trace_id not in raw
        assert envelope.span_id not in raw and envelope.tenant_id not in raw
    # 계층 필드는 sink 독립 ref 에서 파생한 uuid 이고 원본 id 가 아니다.
    root = transport.bodies[0]
    assert json.loads(transport.requests[0]["text"])["id"] == root["id"]


def test_replaying_the_same_events_gives_the_same_ids() -> None:
    first, second = FakeTransport(), FakeTransport()
    _drive(_sink(first))
    _drive(_sink(second))

    ids = lambda t: [(b["id"], b["trace_id"], b.get("parent_run_id")) for b in t.bodies]  # noqa: E731
    assert ids(first) == ids(second), (
        "재시도와 resume 은 같은 run id 를 써야 서버가 중복으로 받는다"
    )


def test_two_runs_never_share_a_trace() -> None:
    transport = FakeTransport()
    sink = _sink(transport)
    _drive(sink, "run-a")
    _drive(sink, "run-b")

    traces = {b["trace_id"] for b in transport.bodies}
    assert len(traces) == 2 and len({b["id"] for b in transport.bodies}) == 8


def test_a_child_after_a_restart_is_attached_by_the_persisted_root_time() -> None:
    """다른 프로세스가 이어 받은 run: 기억한 root 가 없어도 영속 root 시각으로 계층을 만든다."""
    first = FakeTransport()
    _drive(_sink(first))
    root_body = first.bodies[0]

    second = FakeTransport()
    started = datetime.fromisoformat(root_body["start_time"]).astimezone(UTC).isoformat()
    sink = _sink(second, root_started_at=lambda tenant, run: started)
    tracer, _ = tracer_for(sink)
    # root 를 이 프로세스가 보내지 않은 것처럼, root 이벤트 없이 자식만 기록한다.
    record_run(tracer, events=_children_only())

    for child in second.bodies:
        assert child["trace_id"] == root_body["id"]
        assert child["parent_run_id"] == root_body["id"]
        assert child["dotted_order"].startswith(root_body["dotted_order"] + ".")


def _children_only():
    from test.support.trace_sink_kit import EVENTS

    return tuple(e for e in EVENTS if e[0] != "agent.run")


def test_without_a_root_time_children_go_flat_and_are_counted() -> None:
    transport = FakeTransport()
    sink = _sink(transport)
    tracer, _ = tracer_for(sink)
    record_run(tracer, events=_children_only())

    assert len(transport.bodies) == 3
    assert all("trace_id" not in b and "dotted_order" not in b for b in transport.bodies)
    assert sink.stats().flat == 3
    assert sink.stats().failed == 0 and sink.export_counts.failed == 0


def test_an_unreadable_root_time_degrades_to_flat_instead_of_failing() -> None:
    def broken(_tenant: str, _run: str) -> str | None:
        raise RuntimeError("db down")

    transport = FakeTransport()
    sink = _sink(transport, root_started_at=broken)
    tracer, _ = tracer_for(sink)
    record_run(tracer, events=_children_only())

    assert len(transport.bodies) == 3 and sink.stats().flat == 3


def test_tenant_opt_out_and_off_policy_send_nothing() -> None:
    transport = FakeTransport()
    sink = _sink(transport)
    tracer, store = tracer_for(sink)
    record_run(tracer, "run-off", trace_policy_ref="trace-off-v1")

    assert len(store.envelopes) == 4 and transport.requests == []
    assert sink.export(store.envelopes[0], None, tenant_trace_enabled=False) is False
    assert transport.requests == []


def test_a_payload_argument_never_reaches_the_wire() -> None:
    transport = FakeTransport()
    sink = _sink(transport)
    tracer, store = tracer_for(sink)
    record_run(tracer)
    before = len(transport.requests)

    sink.export(store.envelopes[0], {"text": "CANARY-body", "email": "a@b.co"})

    assert "CANARY-body" not in transport.raw and "a@b.co" not in transport.raw
    assert len(transport.requests) == before + 1


def test_a_blocked_event_is_counted_but_is_not_a_delivery_failure() -> None:
    transport = FakeTransport()
    sink = _sink(transport)
    tracer, store = tracer_for(sink)
    record_run(tracer)
    bad = replace(store.envelopes[1], model_name="bad model name with spaces")

    sink.export(bad, None)

    stats = sink.stats()
    assert stats.blocked == 1 and stats.failed == 0
    assert sink.export_counts.failed == 0
    assert ("metadata_value_invalid", 1) in stats.reasons


def test_the_worker_keeps_order_and_flush_waits_for_it() -> None:
    transport = FakeTransport()
    sink = build_langsmith_span_sink(settings(), worker=True, transport=transport)
    tracer, _ = tracer_for(sink)
    record_run(tracer)

    assert sink.force_flush(5000) is True
    sink.shutdown()
    names = [b["name"] for b in transport.bodies]
    assert names == ["agent.run", "privacy.policy_decision", "model.turn", "trace.persist"]
    assert sink.export_counts.succeeded == 4


def test_a_full_queue_drops_new_spans_and_never_blocks_the_caller() -> None:
    transport = FakeTransport()
    transport.gate = threading.Event()
    sink = build_langsmith_span_sink(settings(), worker=True, transport=transport)
    sink._queue.maxsize = 1  # noqa: SLF001 - 작은 대기열을 시험하려는 의도
    tracer, _ = tracer_for(sink)

    record_run(tracer)  # 4건. 하나는 전송 중이고 하나는 대기, 나머지는 버려진다.

    stats = sink.stats()
    assert stats.dropped >= 1
    assert sink.export_counts.failed == stats.dropped
    transport.gate.set()
    assert sink.force_flush(5000) is True
    sink.shutdown()


def test_sink_failures_do_not_raise_into_the_business_path() -> None:
    transport = FakeTransport(status=500)
    sink = build_langsmith_span_sink(settings(), worker=False, transport=transport)
    tracer, store = tracer_for(sink)

    record_run(tracer)  # 예외 없이 끝난다

    assert len(store.envelopes) == 4
    assert sink.export_counts.failed >= 1 and sink.export_counts.succeeded == 0
