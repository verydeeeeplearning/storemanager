"""run 이 **왜 끝났는지**가 트레이스에 실리는가 (PLAN_51 §10.9-1 · `SPEC:1288`).

## 없던 것

`SPEC:1288` 은 `agent.run` 의 필수 속성으로 `termination_reason` 을 **첫째**로 든다. 그런데
`termination_reason` 은 `src/infrastructure/observability/` 전체에서 **0회** 등장했다 —
관측에 한 번도 도달한 적이 없다. 값이 없어서가 아니다: 발화 지점(`composition.py:2447`)이
`outcome.termination_reason` 을 **이미 손에 들고** 분기 조건으로 쓰고 있었다.
`[[readers-without-a-writer]]` 의 또 다른 형태 — 쓸 값이 그 자리에 있는데 넘기지 않았다.

이것은 싱크가 대신 채워줄 수 없다. 토큰·비용은 Langfuse 가 자식 GENERATION 에서 합산해
주지만(실측 `totalCost=47`), *왜 끝났는가* 는 우리만 안다.

## 🔒 `agent.run` 이 아니라 종결 이벤트에 싣는다 — SPEC 에서 벗어난 지점

`ACTIVE_TRACE_BASELINE`(frozen, ref `trace-baseline:runtime-v3`)은 14개 종결 경로 **전부**
에서 `agent.run` 을 **첫 번째**로 고정한다. 즉 `agent.run` 은 계약상 **시작 표지**이고, 그
시점에는 종료 사유가 존재하지 않는다. 베이스라인은 `register_baseline` 이 내용 불일치에
raise 하도록 동결돼 있어(A-6) 순서를 바꾸는 것은 v4 개정 결정이다.

그래서 사유는 **각 분기의 종결 이벤트**가 싣는다:

| 분기 | 종결 이벤트 | 왜 |
|---|---|---|
| 실패 | `guardrail.block` | `_terminal` 이 실패에도 `done=True` 를 준다 |
| 승인 대기 | `approval.gate` | 대기 run 은 `trace.persist` 를 내지 않는다(미완이므로) |
| 완료 | `trace.persist` | 14 경로 전부의 마지막 |

⚠️ 이는 `SPEC:1288` 의 **문자에서 벗어난다**(SPEC 은 `agent.run` 을 지목한다). 위계상
제품SPEC 이 베이스라인보다 위이므로 문자대로 맞추려면 베이스라인 v4 에서 `agent.run` 을
run 종료 시점 span 으로 바꿔야 한다 — **결정 D-10 = A안(현 배선 유지, 2026-08-17 사용자)**.
즉 이 차이는 실수가 아니라 **선택**이며, 여기서 센서로 등재해 둔다
(`[[register-gaps-as-sensors]]` — 의도된 부재는 문서가 아니라 테스트에 적는다).

🔒 **받아들인 대가**: `agent.run` 의 지속시간은 0이고 `termination_reason` 도 거기 없다.
그것을 `agent.run` 에서 찾다가 "없다"로 결론내지 말 것 — 종결 이벤트에 있다.
"""

from __future__ import annotations

from dataclasses import replace

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from src.domain.services.observability import to_langfuse_otlp_attributes
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.pinned_ids import PinnedIdGenerator
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    RuntimeTracePublisher,
    TrajectoryAppendResult,
)

from test.builders import make_run_context
from test.unit.observability.test_usage_projection import _envelope


class _Store:
    def register_baseline(self, **_v: object) -> None:
        return None

    def append_next(self, envelope, *_a, **_kw):  # type: ignore[no-untyped-def]
        return TrajectoryAppendResult("event:1", True), envelope

    def append_many(self, envelopes, *a, **kw):  # type: ignore[no-untyped-def]
        """배치 경로(PLAN_51 §10.9). 대역이 이것을 빼먹으면 배치 발화가 AttributeError 로 죽는다."""
        return [self.append_next(envelope, *a, **kw) for envelope in envelopes]


def _exported_span(event_name: str, **record_kwargs):  # type: ignore[no-untyped-def]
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
    ctx = make_run_context(run_id="run-term")
    ctx = replace(
        ctx,
        policy=replace(
            ctx.policy,
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref="trace-redacted-v1",
        ),
    )
    tracer.record_guarded(ctx, event_name, f"term:{event_name}", **record_kwargs)
    return exported.get_finished_spans()[0]


def test_the_reason_is_projected_when_supplied() -> None:
    attrs = to_langfuse_otlp_attributes(_envelope(), termination_reason="failed")

    assert attrs["storeos.termination_reason"] == "failed"


def test_an_absent_reason_adds_no_attribute() -> None:
    """미지와 값은 다르다 — 모르면 속성을 넣지 않는다."""
    attrs = to_langfuse_otlp_attributes(_envelope())

    assert "storeos.termination_reason" not in attrs


def test_the_reason_reaches_the_exported_span_on_completion() -> None:
    """🔑 3층 관통 — 투영 함수가 아니라 **span 속성**에서 확인한다."""
    span = _exported_span("trace.persist", termination_reason="completed")

    assert span.attributes["storeos.termination_reason"] == "completed"


def test_the_reason_reaches_the_exported_span_on_failure() -> None:
    """실패 run 이 성공 경로로 읽히지 않게 하는 것이 이 값의 용도다."""
    span = _exported_span("guardrail.block", termination_reason="failed")

    assert span.attributes["storeos.termination_reason"] == "failed"


def test_the_reason_reaches_the_exported_span_on_approval_wait() -> None:
    """대기 run 은 `trace.persist` 를 내지 않는다 — 여기가 그 run 의 종결점이다."""
    span = _exported_span("approval.gate", termination_reason="waiting_approval")

    assert span.attributes["storeos.termination_reason"] == "waiting_approval"


def test_every_terminal_branch_of_the_tick_passes_the_reason() -> None:
    """🔒 배선 센서 — 발화 지점이 값을 **손에 들고도 넘기지 않는** 상태로 되돌아가지 않는다.

    이 결함의 원래 모양이 정확히 그것이었다: `outcome.termination_reason` 이 바로 위 줄에서
    분기 조건으로 쓰이는데 발화에는 안 실렸다. 그래서 "값이 있는가" 가 아니라
    **"넘기는가"** 를 본다.
    """
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    source = (root / "src" / "infrastructure" / "composition.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    terminal_events = {"guardrail.block", "approval.gate", "trace.persist"}
    unpassed: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == "record_guarded"):
            continue
        if len(node.args) < 2 or not isinstance(node.args[1], ast.Constant):
            continue
        event = node.args[1].value
        if event not in terminal_events:
            continue
        if not any(kw.arg == "termination_reason" for kw in node.keywords):
            unpassed.append(f"{event} @ line {node.lineno}")

    assert not unpassed, f"종결 발화가 사유를 넘기지 않는다: {unpassed}"
    assert terminal_events, "양성 대조: 검사 대상 이벤트 집합이 비었다"
