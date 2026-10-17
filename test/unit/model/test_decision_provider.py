"""openai SDK 전송 계층 — 실제 SDK 직렬화와 파싱을 `httpx2.MockTransport` 로 확인한다 (dm1).

네트워크 호출은 없다. 설치본 openai 3.28.0 은 HTTP 계층으로 `httpx2` 를 쓴다.
대역은 SDK 객체가 아니라
**전선 위의 JSON** 을 돌려주므로, 요청 본문과 응답 형식은 SDK 가 실제로 만든 것이다.
"""

from __future__ import annotations

import json
from typing import Any

import httpx2
import openai
import pytest
from src.domain.interfaces.ports import ModelDecision
from src.domain.value_objects.decision import (
    ChoiceAnswer,
    ChoiceProbability,
    ChoiceQuestion,
    DecisionChoice,
    DecisionQuestionSet,
    PredicateAnswer,
    RefusalAnswer,
    ScoreAnswer,
    ScoreProbability,
)
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger
from src.infrastructure.model.decision_gateway import (
    DecisionCall,
    DecisionModelGateway,
    DecisionTransportError,
)
from src.infrastructure.model.decision_provider import (
    build_openai_client,
    make_openai_decision_provider,
)
from test.support.decision_kit import (
    Sleeper,
    budget,
    decision_request,
    policy,
    three_questions,
)

_USAGE = {
    "input_tokens": 321,
    "input_tokens_details": {"cache_write_tokens": 0, "cached_tokens": 100},
    "output_tokens": 7,
    "output_tokens_details": {"reasoning_tokens": 0},
    "total_tokens": 328,
}

_THREE_ANSWERS: list[dict[str, Any]] = [
    {"type": "predicate", "name": "is_polite", "probability": 0.93},
    {
        "type": "choice",
        "name": "route",
        "choice": "margin",
        "confidence": 0.81,
        "probabilities": [
            {"value": "margin", "probability": 0.81},
            {"value": "other", "probability": 0.19},
        ],
    },
    {
        "type": "score",
        "name": "quality",
        "score": 1.7,
        "confidence": 0.62,
        "probabilities": [
            {"value": 1, "label": "ok", "probability": 0.3},
            {"value": 2, "label": "good", "probability": 0.7},
        ],
    },
]


class Wire:
    """MockTransport 핸들러와, 그것이 본 요청을 담는 상자."""

    def __init__(self, response: Any = None) -> None:
        self.requests: list[httpx2.Request] = []
        self.response = response or (
            lambda _r: httpx2.Response(
                200, json={"answers": _THREE_ANSWERS, "model": "gpt-6-luna", "usage": _USAGE}
            )
        )

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        result = self.response
        if isinstance(result, BaseException):
            raise result
        return result(request) if callable(result) else result

    def body(self, index: int = 0) -> dict[str, Any]:
        return json.loads(self.requests[index].content)


def _provider(wire: Wire):  # type: ignore[no-untyped-def]
    client = openai.OpenAI(
        api_key="sk-test-key",
        max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(wire)),
    )
    return make_openai_decision_provider(api_key="sk-test-key", client=client)


def _call(text: str = "합성 근거") -> DecisionCall:
    return DecisionCall(model="gpt-6-luna", input_text=text, questions=three_questions())


# --- 요청 ------------------------------------------------------------------


def test_the_request_on_the_wire_is_the_documented_decisions_call() -> None:
    wire = Wire()
    _provider(wire)(_call("합성 근거"))

    assert len(wire.requests) == 1
    request = wire.requests[0]
    assert request.method == "POST" and request.url.path.endswith("/v1/decisions")
    assert request.headers["authorization"] == "Bearer sk-test-key"
    body = wire.body()
    assert set(body) == {"model", "input", "questions"}, (
        "safety_identifier 등 식별자를 보내지 않는다"
    )
    assert body["model"] == "gpt-6-luna" and body["input"] == "합성 근거"
    assert body["questions"] == [
        {"type": "predicate", "name": "is_polite", "instructions": "문장이 공손한가"},
        {
            "type": "choice",
            "name": "route",
            "instructions": "요청을 분류한다",
            "choices": [
                {"value": "schedule", "description": "근무표"},
                {"value": "margin", "description": "마진"},
                {"value": "other", "description": "그 밖"},
            ],
        },
        {
            "type": "score",
            "name": "quality",
            "instructions": "답변 품질",
            "levels": [
                {"label": "bad", "description": "틀림"},
                {"label": "ok", "description": "쓸 만함"},
                {"label": "good", "description": "정확"},
            ],
        },
    ]


def test_boolean_choice_values_stay_booleans_on_the_wire() -> None:
    wire = Wire(
        lambda _r: httpx2.Response(
            200,
            json={
                "answers": [
                    {
                        "type": "choice",
                        "name": "flag",
                        "choice": True,
                        "confidence": 0.9,
                        "probabilities": [{"value": True, "probability": 0.9}],
                    }
                ],
                "model": "gpt-6-luna",
                "usage": _USAGE,
            },
        )
    )
    questions = DecisionQuestionSet(
        (ChoiceQuestion("flag", "참인가", (DecisionChoice(True), DecisionChoice(False))),)
    )
    out = _provider(wire)(DecisionCall("gpt-6-luna", "근거", questions))
    assert wire.body()["questions"][0]["choices"] == [{"value": True}, {"value": False}]
    assert out.answers == (ChoiceAnswer("flag", True, 0.9, (ChoiceProbability(True, 0.9),)),)


# --- 응답 ------------------------------------------------------------------


def test_the_response_becomes_domain_answers_and_a_usage_report() -> None:
    out = _provider(Wire())(_call())
    assert out.answers == (
        PredicateAnswer("is_polite", 0.93),
        ChoiceAnswer(
            "route",
            "margin",
            0.81,
            (ChoiceProbability("margin", 0.81), ChoiceProbability("other", 0.19)),
        ),
        ScoreAnswer(
            "quality", 1.7, 0.62, (ScoreProbability(1, "ok", 0.3), ScoreProbability(2, "good", 0.7))
        ),
    )
    assert (out.input_tokens, out.output_tokens, out.cached_tokens) == (321, 7, 100)
    assert out.model == "gpt-6-luna"


def test_a_refusal_answer_is_kept_in_its_position() -> None:
    wire = Wire(
        lambda _r: httpx2.Response(
            200,
            json={
                "answers": [
                    _THREE_ANSWERS[0],
                    {"type": "refusal", "name": "route"},
                    _THREE_ANSWERS[2],
                ],
                "model": "gpt-6-luna",
                "usage": _USAGE,
            },
        )
    )
    out = _provider(wire)(_call())
    assert out.answers[1] == RefusalAnswer("route")


def test_a_missing_answer_name_is_taken_from_the_question_at_the_same_position() -> None:
    nameless = [{k: v for k, v in a.items() if k != "name"} for a in _THREE_ANSWERS]
    wire = Wire(
        lambda _r: httpx2.Response(
            200, json={"answers": nameless, "model": "gpt-6-luna", "usage": _USAGE}
        )
    )
    out = _provider(wire)(_call())
    assert [a.name for a in out.answers] == ["is_polite", "route", "quality"]


@pytest.mark.parametrize(
    "bad_answer",
    [
        {"type": "predicate", "name": "is_polite", "probability": 1.7},
        {"type": "score", "name": "quality", "score": -3.0, "confidence": 0.5, "probabilities": []},
    ],
)
def test_a_response_the_domain_rejects_keeps_its_usage_but_carries_no_answers(
    bad_answer: dict[str, Any],
) -> None:
    wire = Wire(
        lambda _r: httpx2.Response(
            200,
            json={"answers": [bad_answer], "model": "gpt-6-luna", "usage": _USAGE},
        )
    )
    out = _provider(wire)(_call())
    assert out.answers == () and out.input_tokens == 321


# --- 오류 분류 --------------------------------------------------------------


@pytest.mark.parametrize(
    ("response", "code", "transient"),
    [
        (
            httpx2.Response(
                500, json={"error": {"message": "BODY-SECRET", "type": "server_error"}}
            ),
            "InternalServerError",
            True,
        ),
        (
            httpx2.Response(503, json={"error": {"message": "BODY-SECRET"}}),
            "InternalServerError",
            True,
        ),
        (
            httpx2.Response(429, json={"error": {"message": "BODY-SECRET", "code": "rate_limit"}}),
            "RateLimitError",
            True,
        ),
        (
            httpx2.Response(
                429, json={"error": {"message": "BODY-SECRET", "code": "insufficient_quota"}}
            ),
            "RateLimitError",
            False,
        ),
        (
            httpx2.Response(401, json={"error": {"message": "BODY-SECRET"}}),
            "AuthenticationError",
            False,
        ),
        (
            httpx2.Response(400, json={"error": {"message": "BODY-SECRET"}}),
            "BadRequestError",
            False,
        ),
        (httpx2.Response(404, json={"error": {"message": "BODY-SECRET"}}), "NotFoundError", False),
    ],
)
def test_http_errors_are_classified_and_the_body_never_leaves(
    response: httpx2.Response, code: str, transient: bool
) -> None:
    wire = Wire(response)
    with pytest.raises(DecisionTransportError) as caught:
        _provider(wire)(_call("BODY-SECRET 합성 근거"))
    assert (caught.value.code, caught.value.transient) == (code, transient)
    assert "BODY-SECRET" not in repr(caught.value) + str(caught.value)
    assert len(wire.requests) == 1, "SDK 자체 재시도는 꺼져 있다"


@pytest.mark.parametrize(
    ("raised", "code"),
    [
        (httpx2.ReadTimeout("slow BODY-SECRET"), "APITimeoutError"),
        (httpx2.ConnectError("refused BODY-SECRET"), "APIConnectionError"),
    ],
)
def test_timeouts_and_connection_errors_are_transient(raised: BaseException, code: str) -> None:
    wire = Wire(raised)
    with pytest.raises(DecisionTransportError) as caught:
        _provider(wire)(_call())
    assert (caught.value.code, caught.value.transient) == (code, True)
    assert "BODY-SECRET" not in repr(caught.value)
    assert len(wire.requests) == 1


def test_an_error_that_is_not_an_openai_error_propagates_unchanged() -> None:
    class Boom(Exception):
        pass

    class Decisions:
        def create(self, **_kwargs: Any) -> Any:
            raise Boom("not an SDK error")

    class Client:
        decisions = Decisions()

    provider = make_openai_decision_provider(api_key="sk-test-key", client=Client())
    with pytest.raises(Boom):
        provider(_call())


# --- 클라이언트 조립 --------------------------------------------------------


def test_the_default_client_turns_sdk_retries_off_and_sets_a_timeout() -> None:
    client = build_openai_client(api_key="sk-test-key", timeout_s=7.5)
    assert client.max_retries == 0
    assert client.timeout == 7.5


def test_a_blank_key_is_refused() -> None:
    with pytest.raises(ValueError, match="api_key"):
        make_openai_decision_provider(api_key="  ")


# --- 게이트웨이와 이어서 ------------------------------------------------------


def test_gateway_and_real_sdk_serialization_agree_end_to_end() -> None:
    wire = Wire()
    ledger = InMemoryModelBudgetLedger()
    gateway = DecisionModelGateway(provider=_provider(wire), budget_ledger=ledger, sleep=Sleeper())
    result = gateway.decide(decision_request("합성 근거"), policy(), budget())

    assert result.status == "answered" and result.decision is ModelDecision.EXECUTE
    assert result.usage["input_tokens"] == 321 and result.usage["output_tokens"] == 7
    assert len(wire.requests) == 1
    assert wire.body()["input"] == "합성 근거"


def test_a_server_error_that_never_recovers_stops_at_the_attempt_cap() -> None:
    wire = Wire(httpx2.Response(500, json={"error": {"message": "BODY-SECRET"}}))
    sleeper = Sleeper()
    gateway = DecisionModelGateway(provider=_provider(wire), max_attempts=3, sleep=sleeper)
    result = gateway.decide(decision_request("BODY-SECRET"), policy(), budget())

    assert result.status == "failed"
    assert len(wire.requests) == 3 and len(sleeper.delays) == 2
    assert "BODY-SECRET" not in repr(result)


# --- 호출별 대기 상한 (P71-DMW) -----------------------------------------------


def test_the_per_call_timeout_reaches_the_sdk_request() -> None:
    wire = Wire()
    call = DecisionCall(
        model="gpt-6-luna", input_text="합성 근거", questions=three_questions(), timeout_s=2.5
    )

    _provider(wire)(call)

    timeout = wire.requests[0].extensions["timeout"]
    assert timeout["read"] == 2.5 and timeout["connect"] == 2.5


def test_without_a_per_call_timeout_the_client_default_applies() -> None:
    wire = Wire()

    _provider(wire)(_call())

    timeout = wire.requests[0].extensions["timeout"]
    assert timeout["read"] != 2.5
