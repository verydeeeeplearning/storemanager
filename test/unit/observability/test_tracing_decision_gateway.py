"""Decision 호출도 `model.turn` 계열 span 을 낸다 — 사용량이 두 sink 에서 보인다 (dm1).

`TracingModelGateway` 와 같은 규칙을 Decision 포트에 적용한다.
- 5단 순서(`privacy.policy_decision`, `redaction.apply`, `model.turn`, `output.sanitize`,
  `eval.sample_decision`)를 낸다. `trace.persist` 는 run 종결 이벤트라 이 경계의 것이 아니다.
- `model.turn` 의 사용량은 원장이 확정한 청구 값이다. 없으면 provider 보고 값이다.
- provider 호출 전에 거절한 요청은 `model.turn` 이 아니라 `guardrail.block` 만 남긴다.
- span 에는 답 내용이 아니라 해시 참조만 실린다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.interfaces.ports import DecisionResult, ModelDecision, ModelUsage
from src.domain.services.observability import MODEL_TRACE_EVENT_ORDER
from src.domain.value_objects.decision import RefusalAnswer
from src.infrastructure.observability.tracing_decision_gateway import TracingDecisionGateway

from test.support.decision_kit import budget, decision_request, policy, three_answers

pytestmark = [pytest.mark.security]


def _usage(input_tokens: int = 1_000) -> ModelUsage:
    return ModelUsage(
        input_tokens=input_tokens,
        output_tokens=12,
        model_name="gpt-6-luna",
        latency_ms=33,
        estimated_cost_krw=1,
        usage_provenance="measured",
        usage_estimator_version="provider-reported",
    )


class _Inner:
    def __init__(self, result: DecisionResult | None = None, boom: Exception | None = None) -> None:
        self.calls: list[Any] = []
        self._boom = boom
        self._result = result

    def decide(self, request: Any, _policy: Any, _budget: Any) -> DecisionResult:
        self.calls.append(request)
        if self._boom is not None:
            raise self._boom
        assert self._result is not None
        return self._result


class _Tracer:
    def __init__(self, *, cost_ref: str | None = "model-budget:req-1", charged: Any = None) -> None:
        self.events: list[tuple[str, str | None]] = []
        self.usages: list[Any] = []
        self._cost_ref, self._charged = cost_ref, charged

    def record_guarded(self, _ctx, event_name, _key, **kwargs):  # type: ignore[no-untyped-def]
        self.events.append((event_name, kwargs.get("payload_ref")))

    def record_many_guarded(self, _ctx, specs):  # type: ignore[no-untyped-def]
        for name, _key, kwargs in specs:
            self.events.append((name, kwargs.get("payload_ref")))
            if name == "model.turn":
                self.usages.append(kwargs.get("usage"))

    def model_settlement(self, _ctx, _request_id):  # type: ignore[no-untyped-def]
        return self._cost_ref, self._charged


def _answered() -> DecisionResult:
    return DecisionResult(
        request_id="req-1",
        status="answered",
        decision=ModelDecision.EXECUTE,
        answers=three_answers(),
        usage=_usage(),
    )


def _wrap(inner: _Inner, tracer: _Tracer):  # type: ignore[no-untyped-def]
    seen: list[Any] = []

    def context_for(request: Any) -> object:
        seen.append((request.request_id, request.identity.tenant_id))
        return object()

    return TracingDecisionGateway(inner=inner, tracer=tracer, context_for=context_for), seen


def test_a_decision_call_emits_the_five_model_boundary_events_in_order() -> None:
    inner, tracer = _Inner(_answered()), _Tracer()
    wrapped, seen = _wrap(inner, tracer)

    result = wrapped.decide(decision_request(), policy(), budget())

    assert result.status == "answered"
    assert [n for n, _ in tracer.events] == list(MODEL_TRACE_EVENT_ORDER[:-1])
    assert len(inner.calls) == 1, "데코레이터가 실 호출을 반복하지 않는다"
    assert seen == [("req-1", "t1")], "컨텍스트는 요청의 신원으로 정해진다"
    assert wrapped.last_cost_ref == "model-budget:req-1"


def test_model_turn_reports_the_ledger_charge_when_the_ledger_has_one() -> None:
    charged = _usage(4_000)
    tracer = _Tracer(charged=charged)
    wrapped, _ = _wrap(_Inner(_answered()), tracer)

    wrapped.decide(decision_request(), policy(), budget())

    assert tracer.usages == [charged]


def test_model_turn_falls_back_to_the_provider_report_without_a_ledger_charge() -> None:
    tracer = _Tracer(charged=None)
    wrapped, _ = _wrap(_Inner(_answered()), tracer)
    wrapped.decide(decision_request(), policy(), budget())
    assert tracer.usages == [_usage()]


@pytest.mark.parametrize("status", ["blocked", "failed"])
def test_a_request_rejected_before_the_provider_leaves_only_a_block(status: str) -> None:
    result = DecisionResult(
        request_id="req-1",
        status=status,
        decision=ModelDecision.BLOCK,
        reason="why",  # type: ignore[arg-type]
    )
    tracer = _Tracer()
    wrapped, _ = _wrap(_Inner(result), tracer)

    wrapped.decide(decision_request(), policy(), budget())

    names = [n for n, _ in tracer.events]
    assert names[-1] == "guardrail.block" and "model.turn" not in names


def test_a_billed_but_unusable_response_records_the_spend_and_the_block() -> None:
    result = DecisionResult(
        request_id="req-1",
        status="invalid",
        decision=ModelDecision.BLOCK,
        usage=_usage(),
        reason="decision response violates the question contract",
    )
    tracer = _Tracer()
    wrapped, _ = _wrap(_Inner(result), tracer)

    wrapped.decide(decision_request(), policy(), budget())

    names = [n for n, _ in tracer.events]
    assert "model.turn" in names and names[-1] == "guardrail.block"


def test_without_a_durable_cost_ref_model_turn_is_skipped_but_the_call_survives() -> None:
    tracer = _Tracer(cost_ref=None)
    wrapped, _ = _wrap(_Inner(_answered()), tracer)

    result = wrapped.decide(decision_request(), policy(), budget())

    assert result.status == "answered"
    names = [n for n, _ in tracer.events]
    assert "model.turn" not in names and "guardrail.block" in names


def test_a_provider_exception_leaves_a_block_and_propagates() -> None:
    tracer = _Tracer()
    wrapped, _ = _wrap(_Inner(boom=RuntimeError("down")), tracer)
    with pytest.raises(RuntimeError):
        wrapped.decide(decision_request(), policy(), budget())
    assert "guardrail.block" in [n for n, _ in tracer.events]


def test_span_refs_carry_a_hash_never_the_answers() -> None:
    answers = (*three_answers()[:1], RefusalAnswer("route"), *three_answers()[2:])
    result = DecisionResult(
        request_id="req-1",
        status="answered",
        decision=ModelDecision.EXECUTE,
        answers=answers,
        usage=_usage(),
    )
    tracer = _Tracer()
    wrapped, _ = _wrap(_Inner(result), tracer)

    wrapped.decide(decision_request("고객 홍길동 010-1234-5678"), policy(), budget())

    refs = [ref for _, ref in tracer.events if ref is not None]
    assert refs and all(ref.startswith("model-output:sha256:") for ref in refs)
    dumped = repr(tracer.events)
    assert "0.93" not in dumped and "refusal" not in dumped and "홍길동" not in dumped
