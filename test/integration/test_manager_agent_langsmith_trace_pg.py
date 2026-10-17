# ruff: noqa: F811
"""P71-C08: native 매니저 run 이 LangSmith 로 나갈 때 계층, 사용량, 비용 일치, 단일 목적지 (실 PG).

`test_manager_agent_trace_cost_pg.py` 와 같은 조립(실 PG, 실 게이트웨이, 실 원장,
모델 응답만 고정 대본)을 쓰고 추적기의 sink 만 LangSmith sink(합성 전송 대역)로 바꾼다.
실제 LangSmith 수신은 확인하지 않는다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.interfaces.ports import ModelToolCall
from src.domain.services import observability
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.observability.langsmith_sink import (
    PostgresTraceRootClock,
    build_langsmith_span_sink,
)
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    PostgresTrajectoryStore,
    RuntimeTracePublisher,
)
from src.infrastructure.observability.trace_sink_router import RoutedTraceSink
from src.infrastructure.observability.trace_sink_selection import TraceSinkPlan

from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import (
    drive,
    gateway_for,
)
from test.integration.test_manager_agent_composition_pg import env as env
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import production as production
from test.integration.test_manager_agent_composition_pg import wakeups as wakeups
from test.integration.test_manager_agent_trace_cost_pg import events, ledger
from test.support.trace_sink_kit import FakeTransport, settings

pytestmark = pytest.mark.integration


class Side:
    """Langfuse 자리의 대역. 어떤 span 이 왔는지만 센다."""

    def __init__(self) -> None:
        self.names: list[str] = []

    def export(self, envelope, payload=None, **_kw) -> bool:
        self.names.append(envelope.event_name)
        return True


def rig(production, monkeypatch, *, exporter=None):
    # 이 트리에는 C04b(metrics-only-v1 등록)가 없으므로 이 시험 안에서만
    # payload 없는 export 로 취급한다.
    monkeypatch.setitem(observability.TRACE_POLICY_PAYLOAD_MODE, "metrics-only-v1", "none")
    services, claimed, scope, resolver, _tracer, context, env = production
    transport = FakeTransport()
    sink = exporter or build_langsmith_span_sink(
        settings(),
        worker=False,
        transport=transport,
        root_started_at=PostgresTraceRootClock(env["app"]),
    )
    trajectory = PostgresTrajectoryStore(env["app"])
    tracer = ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(trajectory_store=trajectory, otel_exporter=sink),
        trajectory_store=trajectory,
        run_store=PostgresRunStateStore(env["app"]),
        conn_factory=env["app"],
    )
    return (services, claimed, scope, resolver, tracer, context, env), sink, transport


def script():
    return [
        (
            "",
            (
                ModelToolCall(
                    "task",
                    {"description": "근거 조사", "subagent_type": "margin-research"},
                    "research",
                ),
            ),
        ),
        ("조사할 근거가 없습니다.", ()),
        ("", (ModelToolCall("manager_answer", {"text": "확인했습니다."}, "answer-one"),)),
        ("확인 결과를 대화에 저장했습니다.", ()),
    ]


def test_a_native_run_reaches_langsmith_as_one_trace_with_ledger_usage(production, monkeypatch):
    production, sink, transport = rig(production, monkeypatch)
    gateway, calls = gateway_for(production, script())

    assert drive(production, gateway).termination_reason == "completed"

    _, claimed, _, _, _, context, env = production
    rows = events(env, claimed.run_id)
    bodies = transport.bodies
    assert len(bodies) == len(rows), "영속 이벤트마다 정확히 한 건이 나가야 한다"
    roots = [b for b in bodies if "parent_run_id" not in b]
    assert len(roots) == 1 and roots[0]["name"] == "agent.run"
    assert {b["trace_id"] for b in bodies} == {roots[0]["id"]}
    assert all(b["parent_run_id"] == roots[0]["id"] for b in bodies if b is not roots[0])
    assert all(b["dotted_order"].startswith(roots[0]["dotted_order"]) for b in bodies)
    assert bodies[-1]["name"] == "trace.persist"

    paid = ledger(env, claimed.run_id)
    turns = [b for b in bodies if b["name"] == "model.turn"]
    assert len(turns) == len(paid) == len(calls) == 4
    assert sorted(t["extra"]["metadata"]["cost_ref"] for t in turns) == sorted(
        f"model-budget:{request_id}" for request_id in paid
    )
    usage = {
        t["extra"]["metadata"]["cost_ref"].removeprefix("model-budget:"): t["extra"]["metadata"][
            "usage_metadata"
        ]
        for t in turns
    }
    for request_id, row in paid.items():
        assert usage[request_id]["input_tokens"] == row["actual_input_tokens"]
        assert usage[request_id]["output_tokens"] == row["actual_output_tokens"]
    assert sum(u["total_tokens"] for u in usage.values()) == sum(
        r["actual_input_tokens"] + r["actual_output_tokens"] for r in paid.values()
    )
    others = [b for b in bodies if b["name"] != "model.turn"]
    assert all("usage_metadata" not in b["extra"]["metadata"] for b in others)

    raw = transport.raw
    assert context.identity.actor_id not in raw and "actor" not in raw.lower()
    assert context.identity.trace_id not in raw and claimed.run_id not in raw
    assert sink.stats().failed == 0 and sink.stats().flat == 0


def test_the_persisted_root_time_is_the_exported_root_time(production, monkeypatch):
    production, sink, transport = rig(production, monkeypatch)
    gateway, _ = gateway_for(production, script())
    drive(production, gateway)

    _, claimed, _, _, _, context, env = production
    persisted = PostgresTraceRootClock(env["app"])(context.identity.tenant_id, claimed.run_id)

    root = next(b for b in transport.bodies if b["name"] == "agent.run")
    assert datetime.fromisoformat(persisted) == datetime.fromisoformat(root["start_time"])
    assert PostgresTraceRootClock(env["app"])(context.identity.tenant_id, str(uuid.uuid4())) is None


@pytest.mark.parametrize(
    ("offset", "goes_to"),
    [(timedelta(hours=1), "langfuse"), (timedelta(hours=-1), "langsmith")],
)
def test_the_durable_root_time_decides_the_sink_across_a_switch(
    production, monkeypatch, offset, goes_to
):
    """전환 시각이 root 시작 시각 뒤면 진행 중 run(기존 sink), 앞이면 새 접수(선택된 sink)."""
    _, _, _, _, _, _, env0 = production
    transport = FakeTransport()
    langsmith = build_langsmith_span_sink(
        settings(),
        worker=False,
        transport=transport,
        root_started_at=PostgresTraceRootClock(env0["app"]),
    )
    langfuse = Side()
    now = datetime.now(UTC)
    plan = TraceSinkPlan("langsmith", "langsmith", "langfuse", now + offset)
    router = RoutedTraceSink(
        sinks={"langsmith": langsmith, "langfuse": langfuse},
        plan=plan,
        root_started_at=PostgresTraceRootClock(env0["app"]),
    )
    production, _, _ = rig(production, monkeypatch, exporter=router)
    gateway, _ = gateway_for(production, script())
    drive(production, gateway)

    _, claimed, _, _, _, _, env = production
    persisted = len(events(env, claimed.run_id))
    if goes_to == "langfuse":
        assert len(langfuse.names) == persisted and transport.requests == []
    else:
        assert len(transport.bodies) == persisted and langfuse.names == []
    assert router.stats()["refused"] == {}
