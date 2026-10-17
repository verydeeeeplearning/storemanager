"""소비자 포트 어댑터 - 런타임 소비자의 호출이 dm1 게이트웨이의 규칙을 그대로 지나는가 (P71-DMW).

`RuntimeDecisionPort`(소비자 쪽 얇은 표면)를 dm1 `DecisionModelPort`로 옮기는 어댑터를 확인합니다.
확인하는 것은 세 가지입니다.

1. `purpose`, `request_id`, `timeout_s`가 `DecisionRequest`에 실려 예산 예약과 감사에 쓰입니다.
2. 실제 `DecisionModelGateway`를 지나도 정책 허용이 있을 때만 답이 나옵니다(허용이 없으면 호출 전
   차단).
3. 답이 아닌 결과(차단, 실패, 계약 위반)는 예외로 바뀌어 소비자가 기존 경로로 내려가고, 연속 실패는
   회로 차단기에 쌓입니다.

네트워크 호출은 없습니다. provider는 `ScriptedProvider` 대역입니다.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest
from src.domain.interfaces.ports import (
    DecisionRequest,
    DecisionResult,
    ModelDecision,
    PolicySnapshot,
    TokenBudget,
)
from src.domain.interfaces.ports.runtime_decision import (
    DecisionChoice,
    DecisionLevel,
    DecisionQuestion,
    RuntimeDecisionPort,
    ShadowObservation,
)
from src.domain.value_objects.decision import (
    DECISION_MODEL,
    ChoiceAnswer,
    ChoiceProbability,
    PredicateAnswer,
    RefusalAnswer,
    ScoreAnswer,
    ScoreProbability,
)
from src.infrastructure.model.decision_circuit_breaker import DecisionCircuitBreaker
from src.infrastructure.model.decision_gateway import DecisionModelGateway, DecisionTransportError
from src.infrastructure.model.runtime_decision_port import (
    DecisionCallContext,
    DecisionUnavailable,
    GatewayRuntimeDecisionPort,
)
from test.support import decision_kit as kit

PRED = DecisionQuestion(kind="predicate", name="q_pred", instructions="참인가")
CHOICE = DecisionQuestion(
    kind="choice",
    name="q_choice",
    instructions="하나를 고른다",
    choices=(DecisionChoice("a", "첫째"), DecisionChoice("b", "둘째")),
)
SCORE = DecisionQuestion(
    kind="score",
    name="q_score",
    instructions="얼마나 급한가",
    levels=(DecisionLevel("낮음", "여유 있음"), DecisionLevel("높음", "오늘 안에")),
)


def _context(**overrides: Any) -> DecisionCallContext:
    base: dict[str, Any] = {
        "identity": kit.identity(),
        "policy": kit.policy(),
        "budget": kit.budget(),
    }
    base.update(overrides)
    return DecisionCallContext(**base)


def _gateway(provider: kit.ScriptedProvider, **kwargs: Any) -> DecisionModelGateway:
    return DecisionModelGateway(provider=provider, max_attempts=1, sleep=kit.Sleeper(), **kwargs)


def _port(
    gateway: Any, context: DecisionCallContext | None = None, **kwargs: Any
) -> GatewayRuntimeDecisionPort:
    return GatewayRuntimeDecisionPort(gateway, context or _context(), **kwargs)


def _decide(port: GatewayRuntimeDecisionPort, *questions: DecisionQuestion, **kwargs: Any) -> Any:
    args: dict[str, Any] = {
        "input": "주장과 발췌",
        "questions": questions or (PRED,),
        "purpose": "store_monitor",
        "request_id": "req-1",
        "timeout_s": 4.0,
    }
    args.update(kwargs)
    return port.decide(**args)


class _Spy:
    """dm1 포트 대역. 받은 요청을 기록하고 정해 둔 결과를 돌려준다."""

    def __init__(self, *, status: str = "answered", answers: tuple[Any, ...] | None = None) -> None:
        self.requests: list[DecisionRequest] = []
        self._status = status
        self._answers = answers if answers is not None else (PredicateAnswer("q_pred", 0.9),)

    def decide(
        self, request: DecisionRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> DecisionResult:
        self.requests.append(request)
        if self._status == "answered":
            return DecisionResult(
                request.request_id, "answered", ModelDecision.EXECUTE, answers=self._answers
            )
        return DecisionResult(
            request.request_id,
            self._status,
            ModelDecision.BLOCK,
            reason="spy reason",  # type: ignore[arg-type]
        )


# -- 1. 요청 전달 --------------------------------------------------------------


def test_purpose_request_id_and_timeout_reach_the_decision_request() -> None:
    spy = _Spy()

    _decide(_port(spy), purpose="assistant_query", request_id="asst-dec:s:abc", timeout_s=3.0)

    (request,) = spy.requests
    assert request.model_request.purpose == "assistant_query"
    assert request.request_id == "asst-dec:s:abc"
    assert request.timeout_s == 3.0
    assert request.model_request.model_route == "decision"


def test_the_request_carries_the_frozen_identity_and_a_bound_privacy_decision() -> None:
    spy = _Spy()
    context = _context()

    _decide(_port(spy, context), purpose="store_monitor", request_id="req-9")

    model_request = spy.requests[0].model_request
    privacy = model_request.privacy_decision
    assert model_request.identity is context.identity
    assert privacy is not None
    assert (privacy.request_id, privacy.purpose) == ("req-9", "store_monitor")
    assert privacy.policy_version == context.policy.policy_version
    assert model_request.data_class == "internal"
    assert model_request.provider_allowlist == ("openai",)


def test_the_evidence_travels_as_one_user_message_and_nothing_else() -> None:
    spy = _Spy()

    text = "매장 목록: 칠곡점\n질문: 마진은?"

    _decide(_port(spy), input=text)

    payload = spy.requests[0].model_request.raw_payload
    assert payload == {"messages": [{"role": "user", "content": text}]}


def test_the_timeout_reaches_the_provider_call() -> None:
    provider = kit.ScriptedProvider(kit.provider_decision((PredicateAnswer("q_pred", 0.9),)))

    _decide(_port(_gateway(provider)), timeout_s=2.5)

    assert provider.calls[0].timeout_s == 2.5


def test_the_port_reports_the_decision_model_name() -> None:
    assert _port(_Spy()).model_name == DECISION_MODEL


def test_the_adapter_satisfies_the_consumer_port() -> None:
    assert isinstance(_port(_Spy()), RuntimeDecisionPort)


# -- 2. 실제 게이트웨이를 지난다 ------------------------------------------------


def test_a_real_gateway_answers_a_predicate_when_the_policy_admits_the_model() -> None:
    provider = kit.ScriptedProvider(kit.provider_decision((PredicateAnswer("q_pred", 0.93),)))
    gateway = _gateway(provider)

    answers = _decide(_port(gateway))

    assert [a.probability for a in answers] == [0.93]
    assert provider.calls and provider.calls[0].input_text == "주장과 발췌"
    assert [e["event"] for e in gateway.audit] == ["decision"]
    assert gateway.audit[0]["request"] == "req-1"


def test_a_policy_without_the_decision_grant_blocks_before_any_provider_call() -> None:
    """dm1 위험 2번: 정책 스냅샷에 모델과 provider 허용이 없으면 호출 전에 차단된다."""
    provider = kit.ScriptedProvider()
    gateway = _gateway(provider)
    no_grant = kit.policy(allowed_models=(kit.TEXT_MODEL,), provider_allowlist=("deepseek",))

    with pytest.raises(DecisionUnavailable) as excinfo:
        _decide(_port(gateway, _context(policy=no_grant)))

    assert provider.calls == []
    assert excinfo.value.status == "blocked"


def test_choice_answers_keep_the_value_and_the_per_choice_probabilities() -> None:
    provider = kit.ScriptedProvider(
        kit.provider_decision(
            (
                ChoiceAnswer(
                    "q_choice",
                    "a",
                    0.8,
                    (ChoiceProbability("a", 0.8), ChoiceProbability("b", 0.2)),
                ),
            )
        )
    )

    (answer,) = _decide(_port(_gateway(provider)), CHOICE)

    assert answer.name == "q_choice"
    assert answer.choice == "a"
    assert answer.probabilities == (("a", 0.8), ("b", 0.2))
    assert answer.confidence == 0.8


def test_score_questions_reach_the_gateway_with_their_levels_in_order() -> None:
    spy = _Spy(
        answers=(
            ScoreAnswer(
                "q_score",
                0.75,
                0.9,
                (ScoreProbability(0, "낮음", 0.25), ScoreProbability(1, "높음", 0.75)),
            ),
        )
    )

    _decide(_port(spy), SCORE)

    (sent,) = spy.requests[0].questions.questions
    assert sent.type == "score" and sent.name == "q_score"
    assert [(level.label, level.description) for level in sent.levels] == [
        ("낮음", "여유 있음"),
        ("높음", "오늘 안에"),
    ]


def test_score_answers_keep_the_score_and_the_per_level_probabilities() -> None:
    provider = kit.ScriptedProvider(
        kit.provider_decision(
            (
                ScoreAnswer(
                    "q_score",
                    0.75,
                    0.9,
                    (ScoreProbability(0, "낮음", 0.25), ScoreProbability(1, "높음", 0.75)),
                ),
            )
        )
    )

    (answer,) = _decide(_port(_gateway(provider)), SCORE)

    assert answer.name == "q_score"
    assert answer.score == 0.75
    assert answer.level_probabilities == (("낮음", 0.25), ("높음", 0.75))
    assert answer.confidence == 0.9
    assert answer.probability is None and answer.choice is None


def test_a_score_level_the_question_never_declared_is_an_exception() -> None:
    provider = kit.ScriptedProvider(
        kit.provider_decision(
            (ScoreAnswer("q_score", 0.5, 0.9, (ScoreProbability(1, "없는 등급", 1.0),)),)
        )
    )

    with pytest.raises(DecisionUnavailable) as excinfo:
        _decide(_port(_gateway(provider)), SCORE)

    assert excinfo.value.status == "invalid"


def test_a_model_refusal_for_one_question_is_a_refusal_answer_not_an_error() -> None:
    provider = kit.ScriptedProvider(kit.provider_decision((RefusalAnswer("q_pred"),)))

    (answer,) = _decide(_port(_gateway(provider)))

    assert answer.refusal
    assert answer.probability is None


# -- 3. 답이 아닌 결과는 예외로 바뀐다 -----------------------------------------


@pytest.mark.parametrize("status", ["blocked", "failed", "invalid"])
def test_a_result_that_is_not_an_answer_becomes_an_exception(status: str) -> None:
    with pytest.raises(DecisionUnavailable) as excinfo:
        _decide(_port(_Spy(status=status)))

    assert excinfo.value.status == status
    assert "spy reason" in str(excinfo.value)


def test_a_provider_failure_becomes_an_exception_without_leaking_the_input() -> None:
    provider = kit.ScriptedProvider(DecisionTransportError("APITimeoutError", transient=True))

    with pytest.raises(DecisionUnavailable) as excinfo:
        _decide(_port(_gateway(provider)), input="비밀 질문 원문")

    assert excinfo.value.status == "failed"
    assert "비밀 질문 원문" not in str(excinfo.value)


def test_a_response_that_breaks_the_question_contract_is_an_exception() -> None:
    provider = kit.ScriptedProvider(kit.provider_decision((PredicateAnswer("other_name", 0.9),)))

    with pytest.raises(DecisionUnavailable) as excinfo:
        _decide(_port(_gateway(provider)))

    assert excinfo.value.status == "invalid"


# -- 4. 회로 차단 ---------------------------------------------------------------


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _breaker(clock: _Clock, threshold: int = 2) -> DecisionCircuitBreaker:
    return DecisionCircuitBreaker(failure_threshold=threshold, cooldown_s=30.0, clock=clock)


def test_consecutive_failures_open_the_circuit_and_skip_the_provider() -> None:
    clock = _Clock()
    breaker = _breaker(clock)
    provider = kit.ScriptedProvider(DecisionTransportError("APIConnectionError", transient=False))
    port = _port(_gateway(provider), breaker=breaker)

    for index in range(2):
        with pytest.raises(DecisionUnavailable):
            _decide(port, request_id=f"req-{index}")
    calls_before = len(provider.calls)
    with pytest.raises(DecisionUnavailable) as excinfo:
        _decide(port, request_id="req-3")

    assert len(provider.calls) == calls_before, "열린 회로는 provider 를 부르지 않는다"
    assert excinfo.value.status == "circuit_open"


def test_after_the_cooldown_a_successful_probe_closes_the_circuit() -> None:
    clock = _Clock()
    breaker = _breaker(clock, threshold=1)
    provider = kit.ScriptedProvider(
        DecisionTransportError("APIConnectionError", transient=False),
        kit.provider_decision((PredicateAnswer("q_pred", 0.9),)),
    )
    port = _port(_gateway(provider), breaker=breaker)
    with pytest.raises(DecisionUnavailable):
        _decide(port, request_id="req-1")
    clock.now += 31.0

    answers = _decide(port, request_id="req-2")

    assert answers[0].probability == 0.9
    assert breaker.state == "closed"


def test_policy_blocks_do_not_trip_the_circuit() -> None:
    """정책, privacy, 예산 차단은 provider 장애가 아니다. 호출 전에 끝나 지연도 만들지 않는다."""
    breaker = _breaker(_Clock(), threshold=1)
    no_grant = kit.policy(allowed_models=(kit.TEXT_MODEL,), provider_allowlist=("deepseek",))
    port = _port(_gateway(kit.ScriptedProvider()), _context(policy=no_grant), breaker=breaker)

    for index in range(3):
        with pytest.raises(DecisionUnavailable):
            _decide(port, request_id=f"req-{index}")

    assert breaker.state == "closed"


def test_a_model_refusal_is_not_a_failure_for_the_circuit() -> None:
    breaker = _breaker(_Clock(), threshold=1)
    provider = kit.ScriptedProvider(kit.provider_decision((RefusalAnswer("q_pred"),)))
    port = _port(_gateway(provider), breaker=breaker)

    _decide(port)

    assert breaker.state == "closed"


# -- 5. 그림자 기록 -------------------------------------------------------------


class _Sink:
    def __init__(self, *, fail: bool = False) -> None:
        self.entries: list[Mapping[str, str]] = []
        self._fail = fail

    def record(self, entry: Mapping[str, str]) -> None:
        if self._fail:
            raise RuntimeError("sink down")
        self.entries.append(entry)


def _observation(**overrides: Any) -> ShadowObservation:
    base: dict[str, Any] = {
        "consumer": "grounding",
        "request_id": "ground:run-1:abc",
        "probability": 0.97,
        "decision": "accept",
        "existing": "ungrounded",
    }
    base.update(overrides)
    return ShadowObservation(**base)


def test_a_shadow_observation_is_recorded_through_the_audit_sink() -> None:
    sink = _Sink()
    context = _context()

    _port(_Spy(), context, audit_sink=sink).record_shadow(_observation())

    (entry,) = sink.entries
    assert entry["event"] == "decision.shadow"
    assert entry["request"] == "ground:run-1:abc"
    assert entry["tenant_id"] == context.identity.tenant_id
    assert entry["shadow_consumer"] == "grounding"
    assert entry["shadow_probability"] == "0.97"
    assert entry["shadow_decision"] == "accept"
    assert entry["shadow_existing"] == "ungrounded"
    assert entry["shadow_agree"] == "false"


def test_agreement_is_true_when_decision_and_existing_judgment_match() -> None:
    sink = _Sink()

    _port(_Spy(), audit_sink=sink).record_shadow(
        _observation(decision="accept", existing="grounded")
    )
    _port(_Spy(), audit_sink=sink).record_shadow(
        _observation(consumer="intent", decision="store_margin", existing="store_margin")
    )

    assert [e["shadow_agree"] for e in sink.entries] == ["true", "true"]


def test_no_opinion_decisions_are_neither_agreement_nor_disagreement() -> None:
    sink = _Sink()

    for decision in ("defer", "unavailable"):
        _port(_Spy(), audit_sink=sink).record_shadow(
            _observation(decision=decision, probability=None)
        )

    assert [e["shadow_agree"] for e in sink.entries] == ["none", "none"]
    assert [e["shadow_probability"] for e in sink.entries] == ["", ""]


def test_a_failing_sink_never_breaks_the_caller() -> None:
    _port(_Spy(), audit_sink=_Sink(fail=True)).record_shadow(_observation())


def test_without_a_sink_the_observation_is_only_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("INFO", logger="storeos.decision.shadow"):
        _port(_Spy()).record_shadow(_observation())

    assert any("decision shadow" in r.getMessage() for r in caplog.records)


# -- 6. 요청 계약 -------------------------------------------------------------


@pytest.mark.parametrize("timeout", [0, -1.0, float("nan"), float("inf"), True])
def test_a_decision_request_rejects_a_nonpositive_or_nonfinite_timeout(timeout: Any) -> None:
    with pytest.raises(ValueError):
        DecisionRequest(
            model_request=kit.model_request(), questions=kit.three_questions(), timeout_s=timeout
        )


def test_a_decision_request_without_a_timeout_keeps_the_transport_default() -> None:
    request = DecisionRequest(model_request=kit.model_request(), questions=kit.three_questions())

    assert request.timeout_s is None


def test_the_durable_audit_sink_keeps_the_shadow_fields() -> None:
    """감사 sink 는 허용 목록에 있는 필드만 저장한다. 목록에 없으면 관측이 조용히 사라진다."""
    import json

    from src.infrastructure.model.audit_sink import RepositoryAuditSink

    class _Repo:
        def __init__(self) -> None:
            self.rows: list[Mapping[str, Any]] = []

        def insert(self, table: str, row: Mapping[str, Any], scope: Any) -> None:
            assert table == "audit_log"
            self.rows.append(row)

    repo = _Repo()
    port = _port(_Spy(), audit_sink=RepositoryAuditSink(repo))  # type: ignore[arg-type]

    port.record_shadow(_observation())

    (row,) = repo.rows
    assert row["action"] == "model_gateway.decision.shadow"
    saved = json.loads(row["diff_ref"])
    assert saved["shadow_probability"] == "0.97"
    assert saved["shadow_decision"] == "accept"
    assert saved["shadow_existing"] == "ungrounded"
    assert saved["shadow_agree"] == "false"
    assert saved["shadow_consumer"] == "grounding"
