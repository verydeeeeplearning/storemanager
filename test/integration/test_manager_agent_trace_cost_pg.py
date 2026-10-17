"""P71-C04: native 매니저 run 의 trace 연결과 비용 원장 일치 (실 PG, 실 게이트웨이·원장).

기존 `test_manager_agent_composition_pg.py` 의 조립을 그대로 쓴다. 여기서는 추적기만
기록용 sink 를 가진 실물로 바꾼다. 모델 응답은 고정 대본이지만 예약·정산·원장 행은 실제다.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from src.domain.interfaces.ports import FailureEnvelope, ModelToolCall
from src.domain.services.observability import is_opaque_ref
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.observability import runtime_trace
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.pinned_ids import PinnedIdGenerator
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    PostgresTrajectoryStore,
    RuntimeTracePublisher,
)

from test.builders import make_model_usage
from test.integration.test_manager_agent_composition_pg import (
    _MODEL,
    RecordingGateway,
    count,
    drive,
    gateway_for,
)
from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import env as env
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import production as production
from test.integration.test_manager_agent_composition_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


class RecordingSink:
    """OTel exporter 자리 - export 된 span 의 이름, cost_ref, usage 만 기록한다."""

    def __init__(self) -> None:
        self.spans: list[tuple[str, str | None, object]] = []

    def export(self, envelope, payload=None, *, usage=None, **_kwargs) -> bool:
        self.spans.append((envelope.event_name, envelope.cost_ref, usage))
        return True


def traced(production, exporter=None):
    """추적기만 기록용 sink 를 가진 실물로 바꾼 production 튜플과 sink 를 돌려준다.

    `exporter` 를 주면 그 외부 전송 객체를 쓴다(실 `OtelTraceExporter` 등). 주지 않으면
    export 된 span 의 이름, cost_ref, usage 만 기록하는 대역을 쓴다.
    """
    services, claimed, scope, resolver, _tracer, context, env = production
    sink = exporter if exporter is not None else RecordingSink()
    trajectory = PostgresTrajectoryStore(env["app"])
    tracer = ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(trajectory_store=trajectory, otel_exporter=sink),
        trajectory_store=trajectory,
        run_store=PostgresRunStateStore(env["app"]),
        conn_factory=env["app"],
    )
    return (services, claimed, scope, resolver, tracer, context, env), sink, trajectory


def events(env, run_id):
    return [
        dict(row)
        for row in env["admin"]
        .execute(
            "SELECT event_seq,event_name,span_id,parent_span_id,trace_id,cost_ref "
            "FROM agent_trajectory_events WHERE run_id=%s ORDER BY event_seq",
            (run_id,),
        )
        .fetchall()
    ]


def ledger(env, run_id):
    return {
        row["request_id"]: dict(row)
        for row in env["admin"]
        .execute(
            "SELECT request_id,status,actual_input_tokens,actual_output_tokens,actual_cost_krw,"
            "reported_input_tokens,reported_cost_krw,usage_provenance "
            "FROM model_budget_reservations WHERE run_id=%s",
            (run_id,),
        )
        .fetchall()
    }


def answer_script():
    return [
        ("", (ModelToolCall("manager_answer", {"text": "확인했습니다."}, "answer-one"),)),
        ("확인 결과를 대화에 저장했습니다.", ()),
    ]


def test_a_native_run_has_one_root_and_a_closed_trace(production):
    production, _sink, trajectory = traced(production)
    gateway, calls = gateway_for(production, answer_script())

    outcome = drive(production, gateway)

    assert outcome.termination_reason == "completed" and calls
    _, claimed, _, _, _, context, env = production
    rows = events(env, claimed.run_id)
    roots = [row for row in rows if row["event_name"] == "agent.run"]
    assert len(roots) == 1 and roots[0]["parent_span_id"] is None, rows
    assert all(
        row["parent_span_id"] == roots[0]["span_id"] for row in rows if row is not roots[0]
    ), "모든 span 은 이 run 의 실제 root 를 부모로 가져야 한다"
    assert {row["trace_id"] for row in rows} == {context.identity.trace_id}
    assert rows[-1]["event_name"] == "trace.persist"
    coverage = trajectory.coverage_for_run(
        tenant_id=context.identity.tenant_id,
        run_id=claimed.run_id,
        terminal_status="completed",
    )
    assert coverage.complete, coverage


def test_trace_cost_equals_the_ledger_once_per_request_including_a_child(production):
    production, sink, _ = traced(production)
    responses = [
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
        *answer_script(),
    ]
    gateway, calls = gateway_for(production, responses)

    assert drive(production, gateway).termination_reason == "completed"

    _, claimed, _, _, _, _, env = production
    rows = ledger(env, claimed.run_id)
    assert len(rows) == len(calls) == len(responses)
    turns = [(ref, usage) for name, ref, usage in sink.spans if name == "model.turn"]
    assert sorted(ref for ref, _ in turns) == sorted(
        f"model-budget:{request_id}" for request_id in rows
    ), "원장 요청 1건마다 model.turn 이 정확히 1건이어야 한다"
    for ref, usage in turns:
        row = rows[ref.removeprefix("model-budget:")]
        assert usage is not None and usage["estimated_cost_krw"] == row["actual_cost_krw"]
        assert usage["input_tokens"] == row["actual_input_tokens"]
        assert usage["output_tokens"] == row["actual_output_tokens"]
    assert sum(u["estimated_cost_krw"] for _, u in turns) == sum(
        r["actual_cost_krw"] for r in rows.values()
    )
    assert all(usage is None for name, _, usage in sink.spans if name != "model.turn"), (
        "비용은 model.turn 에만 있다. 부모 span 이 합계를 다시 싣지 않는다"
    )


def test_estimated_provider_usage_is_traced_as_the_charged_amount(production):
    production, sink, _ = traced(production)
    responses = answer_script()
    calls = []

    def provider(payload):
        calls.append(payload)
        text, tool_calls = responses[len(calls) - 1]
        usage = make_model_usage(
            model_name=_MODEL,
            input_tokens=2,
            output_tokens=1,
            usage_provenance="estimated",
            usage_estimator_version="estimator-v1",
        )
        return text, usage, tool_calls

    gateway = RecordingGateway(
        provider=provider,
        provider_name="deepseek",
        model_name=_MODEL,
        budget_ledger=PostgresModelBudgetLedger(production[-1]["app"]),
        provider_attempts=calls,
        fixed_response_count=len(responses),
    )

    assert drive(production, gateway).termination_reason == "completed"

    _, claimed, _, _, _, _, env = production
    rows = ledger(env, claimed.run_id)
    assert rows and all(r["usage_provenance"] == "estimated" for r in rows.values())
    assert all(r["actual_input_tokens"] > r["reported_input_tokens"] for r in rows.values()), (
        "원장은 예약량으로 올려 청구한다. 이 전제가 없으면 아래 단언은 공허하다"
    )
    turns = [(ref, usage) for name, ref, usage in sink.spans if name == "model.turn"]
    assert len(turns) == len(rows)
    for ref, usage in turns:
        row = rows[ref.removeprefix("model-budget:")]
        assert usage["input_tokens"] == row["actual_input_tokens"]
        assert usage["estimated_cost_krw"] == row["actual_cost_krw"]


def test_driving_the_same_run_again_adds_no_trace_event_and_no_ledger_row(production):
    production, sink, _ = traced(production)
    gateway, calls = gateway_for(production, answer_script())
    assert drive(production, gateway).termination_reason == "completed"
    _, claimed, _, _, _, _, env = production

    def snapshot():
        return (
            len(events(env, claimed.run_id)),
            len(ledger(env, claimed.run_id)),
            len(sink.spans),
            len(calls),
            count(env, "agent_manager_message_publications"),
        )

    before = snapshot()

    assert drive(production, gateway).termination_reason == "completed"

    assert snapshot() == before, "resume 이 trace, 원장, 업무 효과를 다시 만들었다"


#: 외부 sink 로 나가는 span 속성 키의 허용 목록. 이 밖의 키(입력, 출력, 프롬프트 본문, 메시지,
#: 도구 인자, 사용자 식별자 등)가 하나라도 나가면 시험이 실패한다. `storeos.*` 는 투영 함수
#: `to_langfuse_otlp_attributes` 가 내는 키만 허용한다.
_ALLOWED_ATTRIBUTE_KEYS = frozenset(
    {
        "langfuse.session.id",
        "langfuse.observation.cost_details",
        "gen_ai.request.model",
        "gen_ai.usage.input_tokens",
        "gen_ai.usage.output_tokens",
        *(
            f"storeos.{name}"
            for name in (
                "span.kind",
                "trace_id",
                "span_id",
                "parent_span_id",
                "traceparent",
                "run_id",
                "event_seq",
                "event_name",
                "tenant_id",
                "store_id",
                "capability",
                "graph_version",
                "prompt_version",
                "agent_version",
                "tool_registry_version",
                "model_policy_version",
                "model_name",
                "data_class",
                "retention_class",
                "policy_snapshot_hash",
                "redaction_policy_ref",
                "trace_policy_ref",
                "payload_ref",
                "payload_ref_acl",
                "termination_reason",
                "usage.input_tokens",
                "usage.output_tokens",
                "usage.latency_ms",
                "usage.cost_krw",
            )
        ),
    }
)
_FORBIDDEN_KEY_PARTS = (
    "actor",
    "user",
    "input.value",
    "output.value",
    "message",
    "payload.redacted",
)
#: 본문 자리에 심는 표식. 하나라도 export 속성 값에 나오면 본문이 새는 것이다.
_CANARY_ANSWER = "CANARY-ANSWER-7f3a91c2-본문"
_CANARY_FINAL = "CANARY-FINAL-5d20b8e4-본문"
_USER_QUESTION = "오늘 메뉴 원가를 확인해 주세요."


class CapturingExporter:
    """실 `OtelTraceExporter` 를 감싸 export 된 봉투를 함께 기록한다."""

    def __init__(self, inner: OtelTraceExporter) -> None:
        self.inner = inner
        self.envelopes: list = []

    def export(self, envelope, payload=None, **kwargs) -> bool:
        self.envelopes.append(envelope)
        return self.inner.export(envelope, payload, **kwargs)


def traced_with_real_exporter(production):
    """실 `OtelTraceExporter` 와 메모리 span 수집기를 단 production 튜플을 돌려준다.

    외부 sink 직전의 span 속성 전체가 수집기에 모인다. 본문이 속성으로 새는지를 투영 함수가
    아니라 실제로 나가는 span 에서 확인하기 위한 조립이다.
    """
    ids = PinnedIdGenerator()
    provider = TracerProvider(id_generator=ids)
    collected = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(collected))
    exporter = CapturingExporter(
        OtelTraceExporter(tracer=provider.get_tracer("c04b"), provider=provider, ids=ids)
    )
    production, _sink, _trajectory = traced(production, exporter)
    return production, collected, exporter


def canary_script():
    return [
        ("", (ModelToolCall("manager_answer", {"text": _CANARY_ANSWER}, "answer-one"),)),
        (_CANARY_FINAL, ()),
    ]


def exported_attributes(collected):
    return [dict(span.attributes or {}) for span in collected.get_finished_spans()]


def leaks(attributes, secrets):
    """허용되지 않은 키, 금지 키 조각, 비밀 값이 들어 있는 속성을 모두 모은다."""
    found = []
    for attrs in attributes:
        for key, value in attrs.items():
            if key not in _ALLOWED_ATTRIBUTE_KEYS:
                found.append(f"허용되지 않은 키: {key}")
            if any(part in key.lower() for part in _FORBIDDEN_KEY_PARTS):
                found.append(f"금지 키: {key}")
            if any(secret and secret in str(value) for secret in secrets):
                found.append(f"비밀 값이 실린 키: {key}")
    return found


def test_manager_spans_leave_as_usage_and_opaque_refs_only(production):
    """native 매니저 run 의 span 이 외부 sink 로 나가되 본문과 actor_id 는 0건이다.

    결정(2026-10-10): 매니저 정책 ref `metrics-only-v1` 은 payload mode `none`(본문 없음)으로
    등록한다. 모델 응답 원문, 도구 인자, 사용자 질문, 기억 문장을 본문 자리에 두고, 실
    `OtelTraceExporter` 가 내는 span 속성 전체에서 찾는다. 사용량은 원장 청구 값과 같아야 한다.
    """
    production, collected, _exporter = traced_with_real_exporter(production)
    gateway, calls = gateway_for(production, canary_script())

    assert drive(production, gateway).termination_reason == "completed" and calls

    _, claimed, _, _, _, context, env = production
    rows = ledger(env, claimed.run_id)
    attributes = exported_attributes(collected)
    assert attributes, "매니저 run 의 span 이 외부 sink 로 나가지 않았다"
    assert len(attributes) == len(events(env, claimed.run_id)), "영속된 span 은 전부 나가야 한다"

    identity = context.identity
    secrets = {
        identity.actor_id,
        identity.caller_actor_id,
        env["access"].actor_id,
        _CANARY_ANSWER,
        _CANARY_FINAL,
        _USER_QUESTION,
        "검증 커피",
        "주말에는 커피 주문이 많습니다.",
    }
    assert leaks(attributes, secrets) == []
    assert {a["storeos.trace_policy_ref"] for a in attributes} == {"metrics-only-v1"}
    assert all(
        is_opaque_ref(a["storeos.payload_ref"]) for a in attributes if "storeos.payload_ref" in a
    )

    turns = [a for a in attributes if a["storeos.event_name"] == "model.turn"]
    assert len(turns) == len(rows) == len(calls), "원장 요청 1건마다 model.turn 이 1건이어야 한다"
    assert sorted(int(a["storeos.usage.input_tokens"]) for a in turns) == sorted(
        r["actual_input_tokens"] for r in rows.values()
    )
    assert sum(int(a["storeos.usage.cost_krw"]) for a in turns) == sum(
        r["actual_cost_krw"] for r in rows.values()
    )
    others = [a for a in attributes if a["storeos.event_name"] != "model.turn"]
    assert all("storeos.usage.cost_krw" not in a for a in others), "비용은 model.turn 에만 있다"


def test_the_leak_scan_finds_a_body_when_a_body_is_really_exported(production):
    """양성 대조: 본문을 싣는 정책이면 같은 검사가 표식을 찾는다.

    위 시험의 '새는 것 0건' 단언이 항상 참인 검사가 아님을 보인다. 같은 run 에서 나간 봉투를
    본문 export 가 허용되는 정책으로 바꿔 실 exporter 에 직접 내보내고, 같은 `leaks` 로 검사한다.
    """
    production, collected, exporter = traced_with_real_exporter(production)
    gateway, _calls = gateway_for(production, canary_script())
    assert drive(production, gateway).termination_reason == "completed"
    assert leaks(exported_attributes(collected), {_CANARY_ANSWER}) == []

    body_policy = replace(
        exporter.envelopes[0],
        trace_policy_ref="trace-redacted-v1",
        redaction_policy_ref="redact-contact-v1",
        data_class="internal",
    )
    assert exporter.inner.export(body_policy, {"note": _CANARY_ANSWER}, span_name="probe")

    found = leaks(exported_attributes(collected), {_CANARY_ANSWER})
    assert any("payload.redacted" in item for item in found), found
    assert any("비밀 값" in item for item in found), found


def test_an_opted_out_tenant_exports_no_manager_span(production, monkeypatch):
    """테넌트가 국외 전송을 끄면 매니저 span 은 영속만 되고 외부로 나가지 않는다."""
    monkeypatch.setattr(runtime_trace, "tenant_trace_enabled", lambda _policy: False)
    production, collected, _exporter = traced_with_real_exporter(production)
    gateway, _calls = gateway_for(production, canary_script())

    assert drive(production, gateway).termination_reason == "completed"

    _, claimed, _, _, _, _, env = production
    assert events(env, claimed.run_id), "durable trajectory 는 남아야 한다"
    assert collected.get_finished_spans() == ()


def test_a_run_that_ends_by_failure_gets_one_root_and_a_closed_trace(production):
    """예외로 끝나 종결 확정된 run 도 trace 가 닫힌다 (모든 실행 유형 공통 종결).

    드라이버가 예외로 끝나면 종결 이벤트를 내는 코드가 없었다. tick 이 종결로 확정한 뒤
    `record_failed_terminal` 이 root, 거절, 종결을 한 번만 남긴다.
    """
    production, _sink, trajectory = traced(production)
    _services, claimed, scope, _resolver, tracer, context, env = production
    queue = PostgresRunQueue(env["app"])
    disposition = queue.record_failure(
        claimed.run_id,
        scope,
        worker_id=claimed.lease_owner,
        run_version=claimed.run_version,
        failure=FailureEnvelope("policy_denied", False, 0, False, None, None),
    )
    assert disposition is not None and disposition.terminal

    tracer.record_failed_terminal(claimed.run_id, context.identity.tenant_id)
    first = events(env, claimed.run_id)
    tracer.record_failed_terminal(claimed.run_id, context.identity.tenant_id)

    assert [row["event_name"] for row in first] == [
        "agent.run",
        "guardrail.block",
        "trace.persist",
    ]
    assert first[0]["parent_span_id"] is None
    assert all(row["parent_span_id"] == first[0]["span_id"] for row in first[1:])
    assert events(env, claimed.run_id) == first, "재호출이 trace 를 중복시켰다"
    coverage = trajectory.coverage_for_run(
        tenant_id=context.identity.tenant_id, run_id=claimed.run_id, terminal_status="failed"
    )
    assert coverage.complete, coverage
    assert tracer.coverage_shortfalls == 0 and tracer.dropped_events == 0


@pytest.mark.parametrize("production", [2], indirect=True)
def test_a_call_limit_stop_closes_the_trace_with_a_block(production):
    """호출 상한 미들웨어가 멈춘 run 의 종결에도 한도 흔적이 남는다 (`budget_exhausted`).

    게이트웨이 거절이 없는 종료라 종결 쪽에서 `guardrail.block` 을 내지 않으면
    `model_block` 경로가 요구하는 이벤트가 빠져 coverage 가 미달이 된다.
    """
    production, _sink, trajectory = traced(production)
    read = ModelToolCall(
        "read_file", {"file_path": "/skills/manager/grant-research/SKILL.md"}, "read-one"
    )
    again = ModelToolCall(
        "read_file", {"file_path": "/skills/manager/grant-research/SKILL.md"}, "read-two"
    )
    gateway, calls = gateway_for(
        production, [("", (read,)), ("", (again,)), ("한도 뒤의 응답입니다.", ())]
    )

    outcome = drive(production, gateway)

    assert (outcome.done, outcome.termination_reason) == (True, "budget_exhausted")
    assert len(calls) == 2
    _, claimed, _, _, tracer, context, env = production
    names = [row["event_name"] for row in events(env, claimed.run_id)]
    assert names.count("agent.run") == 1 and names[-1] == "trace.persist"
    assert "guardrail.block" in names
    coverage = trajectory.coverage_for_run(
        tenant_id=context.identity.tenant_id,
        run_id=claimed.run_id,
        terminal_status="budget_exhausted",
    )
    assert coverage.complete, coverage
    assert tracer.coverage_shortfalls == 0
