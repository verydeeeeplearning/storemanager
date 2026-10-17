"""Decision 기반 grader — 상태 oracle 위에 더하는 품질 신호 (dm1, 사용자 결정 D2-2).

## 무엇을 고정하나

1. grader 의 정체는 질문 문구, 선택지, 임계값, 모델로 정해지고 `grader_version` 문자열에 digest 로
   들어간다. 질문을 한 글자만 고쳐도 후보 manifest 의 `candidate_id` 가 달라져 평가 고정 항목이
   깨진다(C05 `FeatureEvalRunContractV1`).
2. grader 는 예외를 던지지 않는다. 호출이 막히거나 실패하거나 거절당하면 판정은 `unknown` 이고
   C05 판정은 이를 보류(hold)로 읽는다.
3. **Decision 점수만으로 완료 판정을 할 수 없다.** 판정자(judge) 결과는 상태 oracle 이 모두 통과한
   관측에만 붙고, `FeatureEvalObservationV1.passes` 는 oracle 과 judge 를 모두 요구한다.
"""

from __future__ import annotations

import ast
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    DecisionRequest,
    DecisionResult,
    EvalCandidateManifestV1,
    FeatureEvalCaseV1,
    FeatureEvalObservationV1,
    ModelDecision,
    OracleResult,
)
from src.domain.value_objects.decision import (
    DECISION_MODEL,
    PredicateAnswer,
    PredicateQuestion,
    RefusalAnswer,
    ScoreAnswer,
    ScoreLevel,
    ScoreProbability,
    ScoreQuestion,
)
from src.infrastructure.evaluation.decision_grader import (
    DecisionGrader,
    DecisionGraderSpecV1,
    attach_judge,
)
from src.infrastructure.evaluation.experiment_gate import ExperimentThresholds
from src.infrastructure.evaluation.feature_promotion import (
    FeatureEvalRunContractV1,
    FrozenExperimentFacts,
)
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger
from src.infrastructure.model.decision_gateway import DecisionModelGateway
from test.support.decision_kit import ScriptedProvider, Sleeper, budget, model_request, policy
from test.support.decision_kit import provider_decision as _provider_decision
from test.unit.evaluation.test_feature_evaluation import candidate, case

_ROOT = Path(__file__).resolve().parents[3]
RUBRIC = "rubric:preview-clarity"


def _score_spec(**overrides: Any) -> DecisionGraderSpecV1:
    base: dict[str, Any] = dict(
        rubric_ref=RUBRIC,
        name="preview-clarity",
        version="v1",
        question=ScoreQuestion(
            "clarity",
            "점주가 읽을 승인 미리보기가 무엇을 하려는지 분명한가",
            (
                ScoreLevel("unclear", "무엇을 하려는지 알 수 없다"),
                ScoreLevel("partial", "일부만 분명하다"),
                ScoreLevel("clear", "행동과 대상이 분명하다"),
            ),
        ),
        pass_threshold=1.5,
    )
    base.update(overrides)
    return DecisionGraderSpecV1(**base)


def _predicate_spec(**overrides: Any) -> DecisionGraderSpecV1:
    base: dict[str, Any] = dict(
        rubric_ref=RUBRIC,
        name="preview-has-action",
        version="v1",
        question=PredicateQuestion("has_action", "미리보기에 실행할 행동이 적혀 있는가"),
        pass_threshold=0.8,
    )
    base.update(overrides)
    return DecisionGraderSpecV1(**base)


def _judged_case() -> FeatureEvalCaseV1:
    return replace(case(), semantic_rubric_ref=RUBRIC, no_judge_scope=False)


def _manifest(spec: DecisionGraderSpecV1) -> EvalCandidateManifestV1:
    return replace(candidate(), substitution_manifest=(), grader_version=spec.grader_version)


def _observation(
    manifest: EvalCandidateManifestV1,
    case_: FeatureEvalCaseV1,
    *,
    oracle: tuple[str, ...] | None = None,
    repetition: str = "one",
) -> FeatureEvalObservationV1:
    statuses = oracle or ("passed",) * len(case_.required_assertions)
    return FeatureEvalObservationV1(
        candidate_ref=manifest.candidate_id,
        case_id=case_.case_id,
        case_revision=case_.case_revision,
        case_digest=case_.content_digest,
        repetition_id=repetition,
        environment_ref="env:local",
        observed_state_ref="state:verified",
        receipt_refs=(),
        trace_binding_refs=(),
        oracle_results=tuple(
            OracleResult(a, s, "evidence:oracle")  # type: ignore[arg-type]
            for a, s in zip(case_.required_assertions, statuses, strict=True)
        ),
        judge_results=(),
        evaluation_scope="isolated_application",
        substitutions=(),
        skipped_checks=(),
        cost_by_currency=(("KRW", 10),),
        unknown_cost=False,
        latency_breakdown=(("total", 5),),
        error_codes=(),
        gate_refs=(),
        real_model=True,
        real_data=True,
        real_effects=False,
    )


class FakePort:
    """질문 하나에 정해진 `DecisionResult` 를 돌려주는 포트 대역."""

    def __init__(self, outcome: Any) -> None:
        self.outcome = outcome
        self.requests: list[DecisionRequest] = []

    def decide(self, request: DecisionRequest, _policy: Any, _budget: Any) -> DecisionResult:
        self.requests.append(request)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def _answered(answer: Any) -> DecisionResult:
    return DecisionResult(
        request_id="r", status="answered", decision=ModelDecision.EXECUTE, answers=(answer,)
    )


def _grader(spec: DecisionGraderSpecV1, port: Any) -> DecisionGrader:
    return DecisionGrader(
        spec=spec,
        port=port,
        policy=policy(),
        budget=budget(),
        # 신뢰된 조립이 신원과 privacy 판정을 주고, 근거 텍스트는 grader 가 직접 채운다.
        request_for=lambda request_id: model_request("(grader 가 교체한다)", request_id=request_id),
    )


# --- 정체와 고정 -------------------------------------------------------------


def test_the_grader_version_names_the_model_and_a_digest_of_everything_that_judges() -> None:
    spec = _score_spec()
    assert spec.grader_version.startswith("decision-grader:preview-clarity:v1:")
    assert DECISION_MODEL in spec.grader_version
    assert " " not in spec.grader_version
    assert spec.questions_digest == spec.questions.digest


@pytest.mark.parametrize(
    "change",
    [
        {"question": ScoreQuestion("clarity", "다른 문구", _score_spec().question.levels)},
        {
            "question": ScoreQuestion(
                "clarity",
                _score_spec().question.instructions,
                (ScoreLevel("unclear"), ScoreLevel("partial"), ScoreLevel("very-clear")),
            )
        },
        {"pass_threshold": 1.6},
        {"min_confidence": 0.5},
        {"rubric_ref": "rubric:other"},
        {"version": "v2"},
    ],
)
def test_changing_anything_that_judges_changes_the_frozen_grader_version(
    change: dict[str, Any],
) -> None:
    assert _score_spec(**change).grader_version != _score_spec().grader_version


def test_the_frozen_candidate_identity_follows_the_grader() -> None:
    a, b = _manifest(_score_spec()), _manifest(_score_spec(pass_threshold=1.6))
    assert a.candidate_id != b.candidate_id


@pytest.mark.parametrize(
    "bad",
    [
        {"pass_threshold": 0.0},
        {"pass_threshold": 2.5},
        {"pass_threshold": float("nan")},
        {"min_confidence": 1.2},
        {"rubric_ref": "no-colon"},
        {"name": "has space"},
        {"version": ""},
    ],
)
def test_a_grader_spec_must_be_complete(bad: dict[str, Any]) -> None:
    with pytest.raises(InvalidValue):
        _score_spec(**bad)


def test_predicate_thresholds_are_probabilities() -> None:
    _predicate_spec(pass_threshold=1.0)
    for bad in (0.0, 1.01):
        with pytest.raises(InvalidValue):
            _predicate_spec(pass_threshold=bad)
    with pytest.raises(InvalidValue):
        _predicate_spec(min_confidence=0.5)  # predicate 답에는 confidence 가 없다


def test_only_predicate_and_score_questions_can_judge() -> None:
    from src.domain.value_objects.decision import ChoiceQuestion, DecisionChoice

    with pytest.raises(InvalidValue):
        _score_spec(question=ChoiceQuestion("c", "i", (DecisionChoice("a"), DecisionChoice("b"))))


# --- 점수 읽기 ---------------------------------------------------------------


def _score_answer(score: float, confidence: float = 0.7) -> ScoreAnswer:
    return ScoreAnswer("clarity", score, confidence, (ScoreProbability(2, "clear", 0.6),))


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (_score_answer(1.5), "passed"),
        (_score_answer(2.0), "passed"),
        (_score_answer(1.49), "failed"),
        (_score_answer(0.0), "failed"),
    ],
)
def test_a_score_meets_or_misses_the_threshold(answer: ScoreAnswer, status: str) -> None:
    grader = _grader(_score_spec(), FakePort(_answered(answer)))
    grade = grader.grade(
        observation=_observation(_manifest(_score_spec()), _judged_case()), evidence="텍스트"
    )
    assert grade.status == status
    assert grade.value == answer.score and grade.threshold == 1.5
    assert grade.rubric_ref == RUBRIC and grade.grader_version == _score_spec().grader_version
    assert grade.as_judge_result().assertion_ref == RUBRIC


def test_a_predicate_probability_meets_or_misses_the_threshold() -> None:
    spec = _predicate_spec()
    for probability, status in ((0.8, "passed"), (0.95, "passed"), (0.79, "failed")):
        grader = _grader(spec, FakePort(_answered(PredicateAnswer("has_action", probability))))
        grade = grader.grade(
            observation=_observation(_manifest(spec), _judged_case()), evidence="텍스트"
        )
        assert grade.status == status


def test_a_low_confidence_score_is_unknown_not_failed() -> None:
    spec = _score_spec(min_confidence=0.6)
    grader = _grader(spec, FakePort(_answered(_score_answer(2.0, confidence=0.4))))
    grade = grader.grade(observation=_observation(_manifest(spec), _judged_case()), evidence="x")
    assert grade.status == "unknown" and grade.reason == "low_confidence"


def test_a_refusal_is_unknown() -> None:
    grader = _grader(_score_spec(), FakePort(_answered(RefusalAnswer("clarity"))))
    grade = grader.grade(
        observation=_observation(_manifest(_score_spec()), _judged_case()), evidence="x"
    )
    assert grade.status == "unknown" and grade.reason == "model_refused"


@pytest.mark.parametrize("status", ["blocked", "failed", "invalid"])
def test_a_port_that_did_not_answer_makes_the_grade_unknown(status: str) -> None:
    result = DecisionResult(
        request_id="r",
        status=status,
        decision=ModelDecision.BLOCK,
        reason="why",  # type: ignore[arg-type]
    )
    grade = _grader(_score_spec(), FakePort(result)).grade(
        observation=_observation(_manifest(_score_spec()), _judged_case()), evidence="x"
    )
    assert grade.status == "unknown" and grade.reason == f"decision_{status}"
    assert grade.value is None and grade.as_judge_result().status == "unknown"


def test_a_port_that_raises_never_breaks_the_evaluation() -> None:
    grade = _grader(_score_spec(), FakePort(RuntimeError("boom 합성 본문"))).grade(
        observation=_observation(_manifest(_score_spec()), _judged_case()), evidence="x"
    )
    assert grade.status == "unknown" and grade.reason == "port_raised:RuntimeError"
    assert "합성 본문" not in repr(grade)


def test_only_the_product_text_and_one_question_reach_the_port() -> None:
    port = FakePort(_answered(_score_answer(2.0)))
    spec = _score_spec()
    obs = _observation(_manifest(spec), _judged_case())
    _grader(spec, port).grade(observation=obs, evidence="제품이 만든 문장")

    (request,) = port.requests
    assert request.model_request.raw_payload == {
        "messages": [{"role": "user", "content": "제품이 만든 문장"}]
    }
    assert request.questions.questions == (spec.question,)
    dumped = repr(request)
    assert "oracle" not in dumped and "passed" not in dumped, "상태 oracle 결과를 보여주지 않는다"


def test_the_request_id_is_stable_per_attempt_and_differs_across_attempts() -> None:
    spec = _score_spec()
    manifest = _manifest(spec)
    ids = []
    for repetition in ("one", "one", "two"):
        port = FakePort(_answered(_score_answer(2.0)))
        _grader(spec, port).grade(
            observation=_observation(manifest, _judged_case(), repetition=repetition), evidence="x"
        )
        ids.append(port.requests[0].request_id)
    assert ids[0] == ids[1] != ids[2]


def test_grading_the_same_attempt_twice_charges_once_and_the_second_is_unknown() -> None:
    ledger = InMemoryModelBudgetLedger()
    provider = ScriptedProvider(_provider_decision(answers=(_score_answer(2.0),)))
    gateway = DecisionModelGateway(provider=provider, budget_ledger=ledger, sleep=Sleeper())
    spec = _score_spec()
    grader = _grader(spec, gateway)
    obs = _observation(_manifest(spec), _judged_case())

    first = grader.grade(observation=obs, evidence="x")
    second = grader.grade(observation=obs, evidence="x")

    assert (first.status, second.status) == ("passed", "unknown")
    assert second.reason == "decision_blocked"
    assert len(provider.calls) == 1, "같은 시도를 반복해도 모델은 한 번만 불린다"


# --- 관측에 붙이기 -------------------------------------------------------------


def _attached(spec: DecisionGraderSpecV1, answer: Any, **obs_kwargs: Any):  # type: ignore[no-untyped-def]
    manifest = _manifest(spec)
    case_ = _judged_case()
    obs = _observation(manifest, case_, **obs_kwargs)
    grade = _grader(spec, FakePort(_answered(answer))).grade(observation=obs, evidence="x")
    return case_, attach_judge(obs, case_, grade, candidate=manifest)


def test_a_passed_judge_on_passed_oracles_is_case_acceptance() -> None:
    case_, judged = _attached(_score_spec(), _score_answer(2.0))
    assert judged.judge_results[0].status == "passed"
    assert judged.judge_results[0].evidence_ref and judged.judge_results[0].evidence_ref.startswith(
        "decision:sha256:"
    )
    assert judged.passes(case_)


def test_a_failed_or_unknown_judge_blocks_acceptance_even_with_perfect_oracles() -> None:
    case_, failed = _attached(_score_spec(), _score_answer(0.2))
    assert failed.judge_results[0].status == "failed" and not failed.passes(case_)
    case_, unknown = _attached(_score_spec(), RefusalAnswer("clarity"))
    assert unknown.judge_results[0].status == "unknown" and not unknown.passes(case_)


@pytest.mark.parametrize("bad_status", ["failed", "unknown", "skipped", "unavailable"])
def test_a_perfect_judge_never_rescues_a_state_oracle_that_did_not_pass(bad_status: str) -> None:
    case_ = _judged_case()
    count = len(case_.required_assertions)
    statuses = ("passed",) * (count - 1) + (bad_status,)
    spec = _score_spec()
    manifest = _manifest(spec)
    obs = _observation(manifest, case_, oracle=statuses)
    grade = _grader(spec, FakePort(_answered(_score_answer(2.0)))).grade(
        observation=obs, evidence="x"
    )
    judged = attach_judge(obs, case_, grade, candidate=manifest)
    assert judged.judge_results[0].status == "passed"
    assert not judged.passes(case_), "Decision 점수만으로 완료 판정을 하지 않는다"


def test_a_judge_cannot_be_attached_without_state_oracle_results() -> None:
    spec = _score_spec()
    manifest = _manifest(spec)
    case_ = _judged_case()
    bare = replace(_observation(manifest, case_), oracle_results=())
    grade = _grader(spec, FakePort(_answered(_score_answer(2.0)))).grade(
        observation=bare, evidence="x"
    )
    with pytest.raises(InvalidValue, match="oracle"):
        attach_judge(bare, case_, grade, candidate=manifest)
    # 억지로 judge 만 채워도 acceptance 는 성립하지 않는다.
    forced = replace(bare, judge_results=(grade.as_judge_result(),))
    assert not forced.passes(case_)


def test_attach_refuses_mismatches_between_grade_case_candidate_and_observation() -> None:
    spec = _score_spec()
    manifest = _manifest(spec)
    case_ = _judged_case()
    obs = _observation(manifest, case_)
    grade = _grader(spec, FakePort(_answered(_score_answer(2.0)))).grade(
        observation=obs, evidence="x"
    )

    with pytest.raises(InvalidValue, match="no_judge"):
        attach_judge(obs, case(), grade, candidate=manifest)
    with pytest.raises(InvalidValue, match="rubric"):
        attach_judge(
            obs, replace(case_, semantic_rubric_ref="rubric:other"), grade, candidate=manifest
        )
    other_manifest = replace(manifest, source_tree_digest="b" * 64)
    with pytest.raises(InvalidValue, match="candidate"):
        attach_judge(obs, case_, grade, candidate=other_manifest)
    drifted = replace(manifest, grader_version="grader:v1")
    drifted_obs = replace(obs, candidate_ref=drifted.candidate_id)
    with pytest.raises(InvalidValue, match="grader"):
        attach_judge(drifted_obs, case_, grade, candidate=drifted)
    with pytest.raises(InvalidValue, match="already"):
        attach_judge(
            replace(obs, judge_results=(grade.as_judge_result(),)), case_, grade, candidate=manifest
        )


def test_the_rubric_cannot_impersonate_a_state_assertion() -> None:
    spec = _score_spec(rubric_ref="state:one-case")
    manifest = _manifest(spec)
    case_ = replace(case(), semantic_rubric_ref="state:one-case", no_judge_scope=False)
    obs = _observation(manifest, case_)
    grade = _grader(spec, FakePort(_answered(_score_answer(2.0)))).grade(
        observation=obs, evidence="x"
    )
    with pytest.raises(InvalidValue, match="state"):
        attach_judge(obs, case_, grade, candidate=manifest)


# --- C05 평가 고정 항목 ------------------------------------------------------


def _frozen_arms(
    base_spec: DecisionGraderSpecV1, candidate_spec: DecisionGraderSpecV1
) -> tuple[EvalCandidateManifestV1, EvalCandidateManifestV1]:
    base = _manifest(base_spec)
    contender = replace(
        base,
        source_tree_digest="b" * 64,
        baseline_candidate_ref=base.candidate_id,
        grader_version=candidate_spec.grader_version,
    )
    return base, contender


def _run_contract(base_spec: DecisionGraderSpecV1, candidate_spec: DecisionGraderSpecV1):  # type: ignore[no-untyped-def]
    base, contender = _frozen_arms(base_spec, candidate_spec)
    start = datetime(2026, 10, 10, tzinfo=UTC)
    return FeatureEvalRunContractV1(
        cases=(_judged_case(),),
        baseline_manifest=base,
        candidate_manifest=contender,
        thresholds=ExperimentThresholds(50, 0.20, 0, 10, 48),
        observation_started_at=start,
        observation_ended_at=start + timedelta(hours=1),
    )


def test_the_run_contract_accepts_one_grader_on_both_arms() -> None:
    contract = _run_contract(_score_spec(), _score_spec())
    assert contract.baseline_manifest.grader_version == _score_spec().grader_version


def test_the_run_contract_rejects_arms_judged_by_different_graders() -> None:
    with pytest.raises(InvalidValue, match="grader_version"):
        _run_contract(_score_spec(), _score_spec(pass_threshold=1.6))


def test_the_run_contract_changes_when_the_grader_changes() -> None:
    a = _run_contract(_score_spec(), _score_spec())
    b = _run_contract(_score_spec(pass_threshold=1.6), _score_spec(pass_threshold=1.6))
    assert a.contract_digest != b.contract_digest


def test_a_frozen_experiment_must_name_this_grader_as_its_evaluator() -> None:
    spec = _score_spec()
    base, contender = _frozen_arms(spec, spec)
    case_ = _judged_case()
    contract = _run_contract(spec, spec)

    def facts(evaluator_version: str) -> FrozenExperimentFacts:
        return FrozenExperimentFacts(
            experiment_id="exp-1",
            experiment_ref="experiment:one",
            spec_digest="c" * 64,
            dataset_id="dataset-1",
            evaluator_version=evaluator_version,
            baseline_version="baseline",
            candidate_version="candidate",
            eligible_population_ref=f"population:{contract.population_digest}",
            thresholds=ExperimentThresholds(50, 0.20, 0, 10, 48),
            observation_started_at=contract.observation_started_at,
            observation_ended_at=contract.observation_ended_at,
        )

    kwargs = dict(
        cases=(case_,),
        baseline_manifest=base,
        candidate_manifest=contender,
        golden_case_keys=(case_.case_id,),
    )
    frozen = FeatureEvalRunContractV1.from_frozen_experiment(facts(spec.grader_version), **kwargs)
    assert frozen.experiment_ref == "experiment:one"
    with pytest.raises(InvalidValue, match="evaluator"):
        FeatureEvalRunContractV1.from_frozen_experiment(facts("grader:other"), **kwargs)


# --- 구조 센서 ---------------------------------------------------------------


def _source() -> ast.Module:
    path = _ROOT / "src/infrastructure/evaluation/decision_grader.py"
    return ast.parse(path.read_text(encoding="utf-8"))


def test_the_grader_module_never_builds_cases_or_observations_and_never_accepts_a_case() -> None:
    called = {
        node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        for node in ast.walk(_source())
        if isinstance(node, ast.Call)
    }
    assert "passes" not in called, "acceptance 는 FeatureEvalObservationV1.passes 만 가진다"
    assert not ({"FeatureEvalObservationV1", "FeatureEvalCaseV1"} & called)


def test_the_grader_module_does_not_import_a_provider_sdk() -> None:
    imported = {
        (n.module or "") if isinstance(n, ast.ImportFrom) else a.name
        for n in ast.walk(_source())
        for a in (n.names if isinstance(n, ast.Import | ast.ImportFrom) else [])
    } | {n.module or "" for n in ast.walk(_source()) if isinstance(n, ast.ImportFrom)}
    assert not any(m.split(".")[0] in {"openai", "httpx", "httpx2"} for m in imported)
