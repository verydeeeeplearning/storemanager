"""Decisions API 전송 계층 — openai SDK `client.decisions.create` 호출 (dm1, D2-2).

`DecisionModelGateway` 가 privacy 판정, 비식별화, 예산 입장을 **먼저** 끝낸 뒤에만 이 함수를
부른다. 여기서는 전송과 형식 변환만 한다(정책 판단 없음).

- 시크릿은 호출자가 env 에서 읽어 인자로 넘긴다. 이 모듈은 환경을 읽지 않는다.
- `openai` 는 지연 import 한다(미설치·미사용 환경 보호). 시험은 `client` 를 주입해 네트워크 0.
- SDK 자체 재시도는 끈다(`max_retries=0`). 재시도는 게이트웨이가 같은 예약 안에서 상한까지만 한다.
- `safety_identifier` 는 보내지 않는다. 최종 사용자를 식별하는 값은 국외로 내보내지 않는다는
  기존 규칙(`actor_id` 비전송)을 따른다.
- 오류는 `DecisionTransportError(code, transient)` 로 바꾼다. 코드는 예외 클래스 이름이며 응답
  본문과 메시지는 싣지 않는다(본문에 근거 텍스트가 섞일 수 있다).
"""

from __future__ import annotations

from typing import Any

from src.domain.errors import InvalidValue
from src.domain.value_objects.decision import (
    ChoiceAnswer,
    ChoiceProbability,
    DecisionAnswer,
    DecisionQuestionSet,
    PredicateAnswer,
    RefusalAnswer,
    ScoreAnswer,
    ScoreProbability,
)
from src.infrastructure.app_env import env_float
from src.infrastructure.model.decision_gateway import (
    DecisionCall,
    DecisionProvider,
    DecisionTransportError,
    ProviderDecision,
    question_to_wire,
)

#: 재시도해 볼 만한 HTTP 상태. 429 는 아래에서 `insufficient_quota` 를 따로 영구 오류로 본다.
_TRANSIENT_STATUS = frozenset({408, 429})


def build_openai_client(*, api_key: str, timeout_s: float | None = None) -> Any:
    """SDK 재시도를 끈 클라이언트. timeout 은 인자, 없으면 `OPENAI_TIMEOUT_S`(기본 30초)."""
    from openai import OpenAI  # lazy import

    return OpenAI(
        api_key=api_key,
        max_retries=0,
        timeout=timeout_s if timeout_s is not None else env_float("OPENAI_TIMEOUT_S", 30),
    )


def make_openai_decision_provider(
    *, api_key: str, client: Any = None, timeout_s: float | None = None
) -> DecisionProvider:
    """`DecisionModelGateway` 의 provider 를 만든다. `client` 를 주면 그것을 쓴다(시험)."""
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("api_key is required")
    state: dict[str, Any] = {"client": client}

    def provider(call: DecisionCall) -> ProviderDecision:
        if state["client"] is None:
            state["client"] = build_openai_client(api_key=api_key, timeout_s=timeout_s)
        try:
            # 호출마다 주어진 대기 상한이 있으면 클라이언트 기본값 대신 그것을 쓴다.
            extra: dict[str, Any] = {} if call.timeout_s is None else {"timeout": call.timeout_s}
            response = state["client"].decisions.create(
                model=call.model,
                input=call.input_text,
                questions=[question_to_wire(q) for q in call.questions.questions],
                **extra,
            )
        except Exception as exc:
            transport = _classify(exc)
            if transport is None:
                raise
            raise transport from None
        return _provider_decision(response, call.questions)

    return provider


def _classify(exc: BaseException) -> DecisionTransportError | None:
    """openai SDK 예외만 전송 오류로 바꾼다. 그 밖의 예외는 None(호출자가 그대로 올린다)."""
    try:
        import openai
    except Exception:  # noqa: BLE001 — SDK 미설치면 분류할 것이 없다
        return None
    name = type(exc).__name__
    if isinstance(exc, openai.APIStatusError):
        status = int(getattr(exc, "status_code", 0) or 0)
        transient = status in _TRANSIENT_STATUS or status >= 500
        if getattr(exc, "code", None) == "insufficient_quota":
            transient = False
        return DecisionTransportError(name, transient=transient)
    if isinstance(exc, openai.APIConnectionError):  # APITimeoutError 포함
        return DecisionTransportError(name, transient=True)
    if isinstance(exc, openai.OpenAIError):
        return DecisionTransportError(name, transient=False)
    return None


def _provider_decision(response: Any, questions: DecisionQuestionSet) -> ProviderDecision:
    usage = response.usage
    details = getattr(usage, "input_tokens_details", None)
    try:
        answers = _answers(response.answers, questions)
    except (InvalidValue, AttributeError, TypeError):
        # 응답은 받았고 사용량은 청구된다. 답만 비워 게이트웨이가 `invalid` 로 정산하게 한다.
        answers = ()
    return ProviderDecision(
        answers=answers,
        model=str(getattr(response, "model", "") or ""),
        input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
        output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
        cached_tokens=int(getattr(details, "cached_tokens", 0) or 0),
    )


def _answers(raw: Any, questions: DecisionQuestionSet) -> tuple[DecisionAnswer, ...]:
    answers: list[DecisionAnswer] = []
    for index, item in enumerate(raw):
        name = item.name
        if name is None:
            if index >= len(questions.questions):
                raise InvalidValue("unnamed answer beyond the question list")
            name = questions.questions[index].name
        kind = item.type
        if kind == "predicate":
            answers.append(PredicateAnswer(name, item.probability))
        elif kind == "choice":
            answers.append(
                ChoiceAnswer(
                    name,
                    item.choice,
                    item.confidence,
                    tuple(ChoiceProbability(p.value, p.probability) for p in item.probabilities),
                )
            )
        elif kind == "score":
            answers.append(
                ScoreAnswer(
                    name,
                    item.score,
                    item.confidence,
                    tuple(
                        ScoreProbability(p.value, p.label, p.probability)
                        for p in item.probabilities
                    ),
                )
            )
        elif kind == "refusal":
            answers.append(RefusalAnswer(name))
        else:
            raise InvalidValue("unknown answer type")
    return tuple(answers)
