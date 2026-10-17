"""Decision 기반 grader — 상태 oracle 위에 더하는 품질 신호 (dm1, 사용자 결정 D2-2).

C05/C06 평가 계약에는 판정자(judge) 자리가 이미 있다: `FeatureEvalObservationV1.judge_results` 와
`FeatureEvalCaseV1.semantic_rubric_ref`. 지금까지 모든 runner 가 이 자리를 비워 두었다. 이 모듈은
그 자리를 OpenAI Decisions API 의 predicate 또는 score 질문 하나로 채운다.

## 🔒 권한 구분: Decision 점수는 완료 판정이 아니다

| 신호 | 출처 | 할 수 있는 일 |
|---|---|---|
| 상태 oracle | 제품이 실제로 바꾼 DB 사실 | 사례 통과 여부의 본체. 전부 passed 여야 한다 |
| Decision judge | 제품 텍스트의 모델 채점 | 통과한 상태 위에서 품질 미달을 **추가로 거부**한다 |

- 이 모듈은 `FeatureEvalObservationV1` 을 새로 만들지 않고, `passes` 를 호출하지 않는다. 사례
  통과는 `FeatureEvalObservationV1.passes` 만 판단하며 그 함수는 oracle 전부 passed 와 judge
  passed 를 **둘 다** 요구한다.
- `attach_judge` 는 상태 oracle 결과가 하나도 없는 관측에는 judge 를 붙이지 못한다. 억지로
  붙여도 `passes` 는 필요한 assertion 집합이 맞지 않아 거절한다.
- grader 에는 상태 oracle 결과를 보여주지 않는다. 제품이 만든 텍스트와 질문 하나만 보낸다.
- 판단하지 못한 모든 경우(차단, 실패, 계약 위반, 모델 거절, 낮은 confidence, 예외)는 `unknown` 이다.
  C05 판정은 judge 가 `passed`/`failed` 가 아니면 승격 근거로 쓰지 않고 보류한다.

## 평가 고정 항목

`DecisionGraderSpecV1.grader_version` 은 이름, 버전, 모델, 그리고 질문 문구·선택지·레벨·임계값·
rubric 의 digest 를 담는다. 이 값을 `EvalCandidateManifestV1.grader_version` 에 넣으면
질문을 한 글자만 고쳐도 `candidate_id` 가 달라져 C05 의 고정 항목 검사에 걸린다.
`attach_judge` 도 후보 manifest 의
`grader_version` 이 채점한 grader 와 같은지 확인한다.

## 재채점은 한 번만 청구된다

요청 id 는 (후보, 사례, 사례 개정, 반복, grader 버전)에서 결정적으로 만든다.
같은 시도를 다시 채점하면 예산 원장이 이중 예약을 거절하므로
모델은 한 번만 불리고 두 번째 결과는 `unknown` 이다.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    DecisionModelPort,
    DecisionRequest,
    EvalCandidateManifestV1,
    FeatureEvalCaseV1,
    FeatureEvalObservationV1,
    ModelRequest,
    ModelUsage,
    OracleResult,
    PolicySnapshot,
    TokenBudget,
)
from src.domain.interfaces.ports.feature_evaluation import require_ref
from src.domain.value_objects.decision import (
    DECISION_MODEL,
    DecisionQuestionSet,
    PredicateAnswer,
    PredicateQuestion,
    RefusalAnswer,
    ScoreAnswer,
    ScoreQuestion,
)

GradeStatus = Literal["passed", "failed", "unknown"]
_IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def _finite(value: object) -> bool:
    return isinstance(value, float | int) and not isinstance(value, bool) and math.isfinite(value)


@dataclass(frozen=True)
class DecisionGraderSpecV1:
    """질문 하나와 합격선. 이 값 전체가 grader 의 정체다."""

    rubric_ref: str
    name: str
    version: str
    question: PredicateQuestion | ScoreQuestion
    pass_threshold: float
    min_confidence: float | None = None

    def __post_init__(self) -> None:
        require_ref(self.rubric_ref, "rubric_ref")
        for label, value in (("name", self.name), ("version", self.version)):
            if not isinstance(value, str) or _IDENT.fullmatch(value) is None:
                raise InvalidValue(f"grader {label} must be a short identifier")
        if not isinstance(self.question, PredicateQuestion | ScoreQuestion):
            raise InvalidValue("a judge asks one predicate or score question")
        if not _finite(self.pass_threshold) or self.pass_threshold <= 0:
            raise InvalidValue("pass_threshold must be a positive finite number")
        if isinstance(self.question, PredicateQuestion):
            if self.pass_threshold > 1.0:
                raise InvalidValue("a predicate threshold is a probability")
            if self.min_confidence is not None:
                raise InvalidValue("a predicate answer has no confidence")
        elif self.pass_threshold > len(self.question.levels) - 1:
            raise InvalidValue("a score threshold must lie within the level indexes")
        if self.min_confidence is not None and (
            not _finite(self.min_confidence) or not 0 < self.min_confidence <= 1
        ):
            raise InvalidValue("min_confidence must be in (0, 1]")

    @property
    def questions(self) -> DecisionQuestionSet:
        return DecisionQuestionSet((self.question,))

    @property
    def questions_digest(self) -> str:
        return self.questions.digest

    @property
    def spec_digest(self) -> str:
        canonical = json.dumps(
            {
                "model": DECISION_MODEL,
                "questions": self.questions_digest,
                "rubric": self.rubric_ref,
                "threshold": self.pass_threshold,
                "min_confidence": self.min_confidence,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @property
    def grader_version(self) -> str:
        """`EvalCandidateManifestV1.grader_version` 에 넣는 고정 값."""
        return (
            f"decision-grader:{self.name}:{self.version}:{DECISION_MODEL}:{self.spec_digest[:16]}"
        )


@dataclass(frozen=True)
class DecisionGradeV1:
    """채점 한 번의 결과. 사례 통과를 뜻하지 않는다."""

    rubric_ref: str
    grader_version: str
    status: GradeStatus
    request_id: str
    value: float | None = None
    threshold: float | None = None
    reason: str | None = None
    evidence_ref: str | None = None
    usage: ModelUsage | None = None

    def as_judge_result(self) -> OracleResult:
        return OracleResult(self.rubric_ref, self.status, self.evidence_ref)


@dataclass(frozen=True)
class DecisionGrader:
    spec: DecisionGraderSpecV1
    port: DecisionModelPort
    policy: PolicySnapshot
    budget: TokenBudget
    request_for: Callable[[str], ModelRequest]
    """신뢰된 조립이 신원, privacy 판정, 정책 값을 채운 `ModelRequest` 를 요청 id 로 만든다.
    근거 텍스트는 grader 가 직접 넣는다(호출자가 다른 필드를 몰래 싣지 못하게)."""

    def grade(self, *, observation: FeatureEvalObservationV1, evidence: str) -> DecisionGradeV1:
        spec = self.spec
        request_id = self._request_id(observation)
        payload: Mapping[str, Any] = {"messages": [{"role": "user", "content": evidence}]}
        try:
            model_request = replace(self.request_for(request_id), raw_payload=payload)
            result = self.port.decide(
                DecisionRequest(model_request=model_request, questions=spec.questions),
                self.policy,
                self.budget,
            )
        except Exception as exc:  # noqa: BLE001 — 평가는 채점 실패로 중단되지 않는다
            return self._unknown(request_id, f"port_raised:{type(exc).__name__}")
        if not result.answered:
            return self._unknown(request_id, f"decision_{result.status}", usage=result.usage)
        answer = result.answers[0] if result.answers else None
        if isinstance(answer, RefusalAnswer) or answer is None:
            return self._unknown(request_id, "model_refused", result.output_ref, result.usage)
        if isinstance(answer, PredicateAnswer):
            value, confidence = answer.probability, None
        elif isinstance(answer, ScoreAnswer):
            value, confidence = answer.score, answer.confidence
        else:  # validate_answers 가 막지만 방어한다
            return self._unknown(request_id, "unexpected_answer_type", result.output_ref)
        if (
            spec.min_confidence is not None
            and confidence is not None
            and confidence < spec.min_confidence
        ):
            return self._unknown(
                request_id, "low_confidence", result.output_ref, result.usage, value=value
            )
        status: GradeStatus = "passed" if value >= spec.pass_threshold else "failed"
        return DecisionGradeV1(
            rubric_ref=spec.rubric_ref,
            grader_version=spec.grader_version,
            status=status,
            request_id=request_id,
            value=value,
            threshold=spec.pass_threshold,
            evidence_ref=_evidence_ref(result.output_ref),
            usage=result.usage,
        )

    def _request_id(self, observation: FeatureEvalObservationV1) -> str:
        key = "|".join(
            (
                observation.candidate_ref,
                observation.case_id,
                observation.case_revision,
                observation.repetition_id,
                self.spec.grader_version,
            )
        )
        return "grade:" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]

    def _unknown(
        self,
        request_id: str,
        reason: str,
        output_ref: str | None = None,
        usage: ModelUsage | None = None,
        *,
        value: float | None = None,
    ) -> DecisionGradeV1:
        return DecisionGradeV1(
            rubric_ref=self.spec.rubric_ref,
            grader_version=self.spec.grader_version,
            status="unknown",
            request_id=request_id,
            value=value,
            threshold=self.spec.pass_threshold,
            reason=reason,
            evidence_ref=_evidence_ref(output_ref),
            usage=usage,
        )


def _evidence_ref(output_ref: str | None) -> str | None:
    return None if output_ref is None else f"decision:{output_ref}"


def attach_judge(
    observation: FeatureEvalObservationV1,
    case: FeatureEvalCaseV1,
    grade: DecisionGradeV1,
    *,
    candidate: EvalCandidateManifestV1,
) -> FeatureEvalObservationV1:
    """채점 결과를 관측의 `judge_results` 에 붙인 새 관측을 돌려준다.

    붙이는 조건: 사례가 judge 범위이고 rubric 이 같다. rubric 이름이 상태 assertion 과
    겹치지 않는다. 관측이 그 후보의 것이고 grader 가 후보 manifest 에 고정된 것이다.
    이미 judge 가 없고, 상태 oracle 결과가 있다.
    사례 통과 여부는 이 함수가 아니라 `observation.passes(case)` 가 판단한다.
    """
    if case.no_judge_scope or case.semantic_rubric_ref is None:
        raise InvalidValue("case is no_judge_scope and takes no judge result")
    if grade.rubric_ref != case.semantic_rubric_ref:
        raise InvalidValue("grade rubric differs from the case rubric")
    if grade.rubric_ref in case.required_assertions:
        raise InvalidValue("rubric ref collides with a state assertion")
    if candidate.candidate_id != observation.candidate_ref:
        raise InvalidValue("observation does not belong to this candidate")
    if candidate.grader_version != grade.grader_version:
        raise InvalidValue("candidate manifest froze another grader")
    if observation.judge_results:
        raise InvalidValue("observation already carries a judge result")
    if not observation.oracle_results:
        raise InvalidValue("a judge signal needs state oracle results to stand on")
    return replace(observation, judge_results=(grade.as_judge_result(),))
