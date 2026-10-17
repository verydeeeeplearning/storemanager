"""view-016 사진 확인 사례에 Decision grader 를 붙인다 (dm1 사용자 결정 D2-2, p8c2 에서 이식).

처음에는 연락 승인 사례(`view-019.contact-approval-outbox`)에 붙였으나, 그 사례를 만들던
옛 연락 준비 경로를 지우면서 남아 있는 사례 `view-016.normal`(직원 사진 제출, 점주 판정,
재제출)로 옮겼다. 사례를 같은 제품 경로(실제 HTTP API)로 실행하고, 상태 oracle 은 실제 PG
사실로 판정한다. 그 위에 제품이 저장한 텍스트(점주가 사진을 되돌리며 남긴 재요청 사유)를
Decision score 질문으로 채점해 `judge_results` 에 붙인다. 모델은 대역이고 네트워크 호출은 없다.

고정하는 것:
- judge 가 붙기 전에는 사례가 통과하지 않는다(judge 범위 사례는 judge 를 요구한다).
- oracle 과 judge 가 모두 passed 일 때만 `passes` 가 참이다.
- 점수가 낮으면 oracle 이 모두 passed 여도 통과하지 않는다.
- oracle 이 실패한 사례는 만점 judge 도 통과시키지 못한다.
- 모델 호출이 실패하면 judge 는 unknown 이고 평가는 중단되지 않는다.
- 질문이나 임계값을 고치면 후보 manifest 의 `candidate_id` 가 달라진다(평가 고정 항목).
- 채점 입력에는 oracle 문자열이 들어가지 않는다.

실행 조건은 `test_feature_eval_manual_check_pg.py` 와 같다:
`storeos_plan71_eval_` 접두 DB 하나를 가리키는 DSN 세 개,
`STOREOS_FEATURE_EVAL_DATABASE`, `STOREOS_REQUIRE_PG=1`.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from src.domain.value_objects.decision import (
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
from src.infrastructure.evaluation.manual_check_scenario import EVIDENCE_APPEND_ONLY, UNCLEAR_NOTE
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger
from src.infrastructure.model.decision_gateway import DecisionModelGateway, DecisionTransportError

from test.integration import test_feature_eval_manual_check_pg as manual_pg
from test.integration.feature_eval_support import (
    pg_migrated as pg_migrated,
)
from test.integration.test_feature_eval_manual_check_pg import attempt, run
from test.integration.test_manual_check_photo_view_pg import _seed as _seed
from test.integration.test_manual_check_photo_view_pg import storage as storage
from test.support.decision_kit import (
    ScriptedProvider,
    Sleeper,
    budget,
    model_request,
    policy,
    provider_decision,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]

RUBRIC = "rubric:resubmission-reason-clarity"
SPEC = DecisionGraderSpecV1(
    rubric_ref=RUBRIC,
    name="resubmission-reason-clarity",
    version="v1",
    question=ScoreQuestion(
        "clarity",
        "점주가 사진을 되돌리며 남긴 사유가 직원에게 무엇을 고치라는 말인지 분명한가",
        (
            ScoreLevel("unclear", "고칠 점을 알 수 없다"),
            ScoreLevel("partial", "일부만 분명하다"),
            ScoreLevel("clear", "고칠 점이 분명하다"),
        ),
    ),
    pass_threshold=1.5,
)


@pytest.fixture
def judged_manual_check_case(monkeypatch: pytest.MonkeyPatch) -> None:
    """같은 사진 확인 사례를 judge 범위로 바꾸고, 후보가 이 grader 를 고정하게 한다."""
    original_case = manual_pg.manual_check_normal_case
    original_candidate = manual_pg.build_candidate

    def judged_case(**kwargs: Any) -> Any:
        return replace(original_case(**kwargs), semantic_rubric_ref=RUBRIC, no_judge_scope=False)

    def frozen_candidate(**kwargs: Any) -> Any:
        return replace(original_candidate(**kwargs), grader_version=SPEC.grader_version)

    monkeypatch.setattr(manual_pg, "manual_check_normal_case", judged_case)
    monkeypatch.setattr(manual_pg, "build_candidate", frozen_candidate)


def _product_text(pg_admin: Any) -> str:
    """제품이 저장한 점주의 재요청 사유. oracle 결과 문자열이 아니다."""
    row = pg_admin.execute(
        "SELECT note FROM manual_check_judgments WHERE judgment='INVALID'"
    ).fetchone()
    assert row is not None and row["note"], "채점할 제품 텍스트(재요청 사유)가 없다"
    return str(row["note"])


def _grader(provider: ScriptedProvider) -> tuple[DecisionGrader, InMemoryModelBudgetLedger]:
    ledger = InMemoryModelBudgetLedger()
    gateway = DecisionModelGateway(provider=provider, budget_ledger=ledger, sleep=Sleeper())
    grader = DecisionGrader(
        spec=SPEC,
        port=gateway,
        policy=policy(),
        budget=budget(),
        request_for=lambda request_id: model_request("(교체됨)", request_id=request_id),
    )
    return grader, ledger


def _score(value: float) -> Any:
    return provider_decision(
        answers=(ScoreAnswer("clarity", value, 0.8, (ScoreProbability(2, "clear", 0.7),)),)
    )


def _rewrite_evidence(pg_admin: Any) -> Any:
    """제품이 증거 행을 고쳐 쓰는 회귀. append-only oracle 이 실패해야 한다."""

    def mutate(script: Any) -> Any:
        def run_then_rewrite(probe: Any) -> None:
            script.run(probe)
            pg_admin.execute("UPDATE manual_checks SET status='PASS' WHERE manual_id='오픈 사진'")

        return replace(script, run=run_then_rewrite)

    return mutate


def test_oracle_and_judge_together_accept_the_case(
    judged_manual_check_case, _seed, app_conn_factory, pg_admin, storage
):
    runner, fixture, case = attempt(app_conn_factory, pg_admin, storage)
    observed = run(runner, fixture)

    assert all(r.status == "passed" for r in observed.oracle_results)
    assert not observed.judge_results
    assert not observed.passes(case), "judge 범위 사례는 judge 가 붙기 전에 통과하지 않는다"
    assert fixture.candidate.grader_version == SPEC.grader_version

    provider = ScriptedProvider(_score(2.0))
    grader, ledger = _grader(provider)
    grade = grader.grade(observation=observed, evidence=_product_text(pg_admin))
    judged = attach_judge(observed, case, grade, candidate=fixture.candidate)

    assert grade.status == "passed" and grade.usage is not None
    assert judged.passes(case)
    assert len(provider.calls) == 1 and "clarity" in repr(provider.calls[0].questions)
    # 채점 입력은 제품 텍스트이며 oracle 결과가 아니다.
    sent = provider.calls[0].input_text
    assert sent == UNCLEAR_NOTE
    assert "oracle" not in sent and "state:" not in sent
    assert len(ledger._records) == 1


def test_a_low_score_rejects_a_case_whose_state_oracles_all_passed(
    judged_manual_check_case, _seed, app_conn_factory, pg_admin, storage
):
    runner, fixture, case = attempt(app_conn_factory, pg_admin, storage)
    observed = run(runner, fixture)
    assert all(r.status == "passed" for r in observed.oracle_results)

    grader, _ = _grader(ScriptedProvider(_score(0.4)))
    grade = grader.grade(observation=observed, evidence=_product_text(pg_admin))
    judged = attach_judge(observed, case, grade, candidate=fixture.candidate)

    assert grade.status == "failed"
    assert not judged.passes(case)


def test_a_perfect_judge_cannot_rescue_a_product_whose_state_oracle_failed(
    judged_manual_check_case, _seed, app_conn_factory, pg_admin, storage
):
    runner, fixture, case = attempt(
        app_conn_factory, pg_admin, storage, mutate=_rewrite_evidence(pg_admin)
    )
    observed = run(runner, fixture)
    statuses = {r.assertion_ref: r.status for r in observed.oracle_results}
    assert statuses[EVIDENCE_APPEND_ONLY] == "failed"

    grader, _ = _grader(ScriptedProvider(_score(2.0)))
    grade = grader.grade(observation=observed, evidence=_product_text(pg_admin))
    judged = attach_judge(observed, case, grade, candidate=fixture.candidate)

    assert grade.status == "passed", "judge 는 만점이다"
    assert not judged.passes(case), "Decision 점수만으로 완료 판정을 하지 않는다"


def test_a_failing_model_call_leaves_the_judge_unknown_and_the_evaluation_alive(
    judged_manual_check_case, _seed, app_conn_factory, pg_admin, storage
):
    runner, fixture, case = attempt(app_conn_factory, pg_admin, storage)
    observed = run(runner, fixture)

    provider = ScriptedProvider(DecisionTransportError("InternalServerError", transient=True))
    grader, ledger = _grader(provider)
    grade = grader.grade(observation=observed, evidence=_product_text(pg_admin))
    judged = attach_judge(observed, case, grade, candidate=fixture.candidate)

    assert grade.status == "unknown" and grade.reason == "decision_failed"
    assert judged.judge_results[0].status == "unknown"
    assert not judged.passes(case)
    assert len(provider.calls) == 2, "재시도는 기본 상한(2회)에서 멈춘다"
    assert all(r.usage is None for r in ledger._records.values()), "실패한 호출은 정산되지 않는다"


def test_changing_the_question_changes_the_frozen_candidate(
    judged_manual_check_case, _seed, app_conn_factory, pg_admin, storage
):
    _runner, fixture, _case = attempt(app_conn_factory, pg_admin, storage)
    stricter = replace(SPEC, pass_threshold=1.9)
    other = replace(fixture.candidate, grader_version=stricter.grader_version)
    assert other.candidate_id != fixture.candidate.candidate_id
