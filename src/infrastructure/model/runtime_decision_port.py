"""런타임 소비자 포트 어댑터 - 소비자의 Decision 호출을 dm1 게이트웨이로 옮긴다 (P71-DMW).

## 포트를 하나로 줄이는 방법

소비자(근거 대조, 점주 질문 분류)는 `RuntimeDecisionPort`만 압니다. 이 어댑터가 그 호출을
`DecisionModelPort`(dm1)의 `DecisionRequest`로 바꿔 게이트웨이에 넘깁니다. 소비자가 신원, 정책,
privacy 판정을 직접 만들지 않으므로 소비자 코드와 시험 112건은 바뀌지 않습니다. 대신 이 어댑터가
호출 문맥(`DecisionCallContext`)을 한 번 받아 모든 호출에 같은 값으로 싣습니다.

| 소비자가 주는 값 | dm1에서 쓰이는 자리 |
|---|---|
| `purpose` | `ModelRequest.purpose`와 `PrivacyDecision.purpose`. 예산 예약과 감사가 읽는다 |
| `request_id` | `ModelRequest.request_id`. 원장이 중복 예약을 판정하는 키이자 감사 대상 |
| `timeout_s` | `DecisionRequest.timeout_s`. 전송 계층 호출의 대기 상한 |
| `input` | user 메시지 한 건(`raw_payload["messages"]`). 비식별화와 개인정보 검사가 읽는다 |
| `questions` | `DecisionQuestionSet`. predicate, choice, score |

## 결과는 예외로 바꾼다

dm1은 실패를 결과 타입으로 돌려주고, 소비자는 어떤 예외든 기존 경로로 내려갑니다. 이 어댑터가 둘을
잇습니다. `answered`가 아닌 결과는 `DecisionUnavailable`로 올립니다. 모델이 질문 하나를 거절한 것은
`answered` 안의 답이므로 예외가 아닙니다.

## 회로 차단

provider 장애(`failed`, `invalid`)만 차단기에 실패로 쌓습니다. 정책, privacy, 예산 차단(`blocked`)은
호출 전에 끝나 지연을 만들지 않으므로 실패가 아닙니다. 탐침이 provider에 닿지 못했을 때는 차단기를
풀어 다음 호출이 다시 탐침이 되게 합니다.

## 그림자 기록

`record_shadow`는 소비자가 보낸 관측을 기존 감사 sink(`RepositoryAuditSink`, 이벤트
`decision.shadow`)와 로그에 남깁니다. 새 표를 만들지 않습니다. 기록 실패는 호출자에게 닿지 않습니다.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from src.domain.interfaces.ports import (
    AuditSink,
    DecisionModelPort,
    DecisionRequest,
    ModelRequest,
    PolicySnapshot,
    PrivacyDecision,
    RuntimeIdentity,
    TokenBudget,
)
from src.domain.interfaces.ports import runtime_decision as consumer
from src.domain.value_objects import decision as contract
from src.infrastructure.model.decision_circuit_breaker import DecisionCircuitBreaker

__all__ = ["DecisionCallContext", "DecisionUnavailable", "GatewayRuntimeDecisionPort"]

_log = logging.getLogger(__name__)
_shadow_log = logging.getLogger("storeos.decision.shadow")

_REDACTION_PROFILE = "default"
#: 내부 운영 데이터 등급. 기존 모델 호출(점주 질문 분류, 근거 대조)과 같은 표를 쓴다.
_DATA_CLASS_ROW = "DCM-001"
_NO_OPINION = frozenset({"defer", "unavailable"})


@dataclass(frozen=True)
class DecisionCallContext:
    """한 소비자 호출 지점의 얼린 문맥. 정책 판단에 쓰는 값이므로 호출 지점이 정한다."""

    identity: RuntimeIdentity
    policy: PolicySnapshot
    budget: TokenBudget


class DecisionUnavailable(Exception):
    """Decision이 쓸 수 있는 답을 주지 못했다. 소비자는 기존 경로로 내려간다.

    `status`는 dm1 결과 상태(`blocked`, `failed`, `invalid`) 또는 `circuit_open`, `error`다.
    메시지에는 사유 코드만 싣는다. 요청 본문과 응답 본문은 싣지 않는다.
    """

    def __init__(self, status: str, reason: str) -> None:
        super().__init__(f"decision {status}: {reason}")
        self.status = status
        self.reason = reason


class GatewayRuntimeDecisionPort:
    """`RuntimeDecisionPort`와 `ShadowRecorder` 구현. 호출은 dm1 `DecisionModelPort`를 지난다."""

    def __init__(
        self,
        gateway: DecisionModelPort,
        context: DecisionCallContext,
        *,
        breaker: DecisionCircuitBreaker | None = None,
        audit_sink: AuditSink | None = None,
        model_name: str = contract.DECISION_MODEL,
    ) -> None:
        self.gateway = gateway
        self.context = context
        self.breaker = breaker
        self.audit_sink = audit_sink
        self._model_name = model_name

    @property
    def model_name(self) -> str:
        return self._model_name

    # -- RuntimeDecisionPort ----------------------------------------------

    def decide(
        self,
        *,
        input: str,  # noqa: A002 - 포트 시그니처와 같은 이름
        questions: Sequence[consumer.DecisionQuestion],
        purpose: str,
        request_id: str,
        timeout_s: float,
    ) -> tuple[consumer.DecisionAnswer, ...]:
        # 요청 모양 오류(프로그래밍 오류)는 차단기를 건드리기 전에 드러낸다.
        request = self._request(input, questions, purpose, request_id, timeout_s)
        if self.breaker is not None and not self.breaker.allow():
            raise DecisionUnavailable("circuit_open", "too many consecutive provider failures")
        try:
            result = self.gateway.decide(request, self.context.policy, self.context.budget)
        except Exception as exc:
            self._report("failure")
            raise DecisionUnavailable("error", type(exc).__name__) from exc

        if result.status == "answered":
            self._report("success")
            return self._answers(result.answers)
        if result.status == "blocked":
            self._report("neutral")
        else:
            self._report("failure")
        raise DecisionUnavailable(result.status, result.reason or "no reason")

    # -- ShadowRecorder ---------------------------------------------------

    def record_shadow(self, observation: consumer.ShadowObservation) -> None:
        agree = self._agreement(observation)
        probability = "" if observation.probability is None else str(observation.probability)
        _shadow_log.info(
            "decision shadow consumer=%s request=%s probability=%s "
            "decision=%s existing=%s agree=%s",
            observation.consumer,
            observation.request_id,
            probability or "-",
            observation.decision,
            observation.existing,
            agree,
        )
        if self.audit_sink is None:
            return
        identity = self.context.identity
        entry = {
            "event": "decision.shadow",
            "request": observation.request_id,
            "tenant_id": identity.tenant_id,
            "actor_id": identity.actor_id,
            "run_id": identity.run_id,
            "data_class": "internal",
            "shadow_consumer": observation.consumer,
            "shadow_probability": probability,
            "shadow_decision": observation.decision,
            "shadow_existing": observation.existing,
            "shadow_agree": agree,
        }
        try:
            self.audit_sink.record(entry)
        except Exception as exc:  # noqa: BLE001 - 관측 실패가 소비자의 판단을 바꾸면 안 된다
            _log.warning(
                "decision shadow audit record failed and was isolated: %s", type(exc).__name__
            )

    # -- 내부 -------------------------------------------------------------

    def _report(self, outcome: str) -> None:
        if self.breaker is None:
            return
        if outcome == "success":
            self.breaker.record_success()
        elif outcome == "failure":
            self.breaker.record_failure()
        else:
            self.breaker.release()

    @staticmethod
    def _agreement(observation: consumer.ShadowObservation) -> str:
        """Decision이 의견을 냈을 때만 기존 판단과 같은지 말한다. 의견이 없으면 `none`."""
        if observation.decision in _NO_OPINION:
            return "none"
        if observation.consumer == "grounding":
            decided_grounded = observation.decision == "accept"
            return str(decided_grounded == (observation.existing == "grounded")).lower()
        return str(observation.decision == observation.existing).lower()

    def _request(
        self,
        text: str,
        questions: Sequence[consumer.DecisionQuestion],
        purpose: str,
        request_id: str,
        timeout_s: float,
    ) -> DecisionRequest:
        ctx = self.context
        privacy = PrivacyDecision(
            decision_id=f"pd:{request_id}",
            request_id=request_id,
            purpose=purpose,  # type: ignore[arg-type]
            data_class="internal",
            allowed_provider_transfer=True,
            redaction_profile=_REDACTION_PROFILE,
            trace_policy="redacted_trace",
            legal_basis="legitimate_interest",
            consent_refs=(),
            policy_version=ctx.policy.policy_version,
            data_classification_row_id=_DATA_CLASS_ROW,
            data_classification_policy_ref=ctx.policy.data_classification_policy_ref,
        )
        model_request = ModelRequest(
            request_id=request_id,
            identity=ctx.identity,
            purpose=purpose,  # type: ignore[arg-type]
            data_class="internal",
            pii_categories=(),
            consent_refs=(),
            legal_basis="legitimate_interest",
            redaction_profile=_REDACTION_PROFILE,
            trace_policy="redacted_trace",
            eval_sampling_policy="none",
            retention_class="short",
            provider_allowlist=(contract.DECISION_PROVIDER,),
            model_policy_version=ctx.policy.model_policy_version,
            prompt_ref=f"decision:{purpose}",
            privacy_decision=privacy,
            raw_payload={"messages": [{"role": "user", "content": text}]},
            model_route="decision",
        )
        return DecisionRequest(
            model_request=model_request,
            questions=contract.DecisionQuestionSet(tuple(_question(q) for q in questions)),
            timeout_s=timeout_s,
        )

    @staticmethod
    def _answers(answers: Sequence[contract.DecisionAnswer]) -> tuple[consumer.DecisionAnswer, ...]:
        return tuple(_answer(answer) for answer in answers)


def _question(question: consumer.DecisionQuestion) -> contract.DecisionQuestion:
    if question.kind == "predicate":
        return contract.PredicateQuestion(question.name, question.instructions)
    if question.kind == "score":
        return contract.ScoreQuestion(
            question.name,
            question.instructions,
            tuple(contract.ScoreLevel(level.label, level.description) for level in question.levels),
        )
    return contract.ChoiceQuestion(
        question.name,
        question.instructions,
        tuple(contract.DecisionChoice(c.value, c.description) for c in question.choices),
    )


def _answer(answer: contract.DecisionAnswer) -> consumer.DecisionAnswer:
    if isinstance(answer, contract.RefusalAnswer):
        return consumer.DecisionAnswer(name=answer.name, refusal="refusal")
    if isinstance(answer, contract.PredicateAnswer):
        return consumer.DecisionAnswer(name=answer.name, probability=answer.probability)
    if isinstance(answer, contract.ChoiceAnswer):
        return consumer.DecisionAnswer(
            name=answer.name,
            choice=str(answer.choice),
            probabilities=tuple((str(p.value), p.probability) for p in answer.probabilities),
            confidence=answer.confidence,
        )
    if isinstance(answer, contract.ScoreAnswer):
        return consumer.DecisionAnswer(
            name=answer.name,
            score=float(answer.score),
            level_probabilities=tuple((p.label, p.probability) for p in answer.probabilities),
            confidence=answer.confidence,
        )
    raise DecisionUnavailable("invalid", "unexpected answer type")
