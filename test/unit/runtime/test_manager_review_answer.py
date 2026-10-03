"""Review wording cannot turn model summaries or completion candidates into work receipts."""

from types import SimpleNamespace

from src.domain.entities.manager_intelligence import ManagerNextActionCandidate
from src.domain.entities.manager_next_action import NextActionKind
from src.infrastructure.runtime.manager_review_answer import manager_review_answer


def prepared(index):
    return SimpleNamespace(
        draft=SimpleNamespace(
            item_index=index,
            payload=SimpleNamespace(feature_id="F05", operational_goal="송금을 완료했어요."),
        )
    )


def test_completion_candidate_is_rendered_as_review_without_claiming_completed_work():
    candidate = ManagerNextActionCandidate(
        NextActionKind.COMPLETION_CANDIDATE,
        ("evidence:actual",),
        None,
        {},
        "result:margin_assessment",
        "evidence_complete",
        "observed",
        (),
        None,
        None,
    )
    answer = manager_review_answer(((prepared(0), candidate),))
    assert "완료 근거 검토 필요" in answer and "검토할 업무 계획 1개" in answer
    assert "송금" not in answer and "완료했" not in answer and "접수했" not in answer


def test_twenty_items_and_all_missing_inputs_fit_retained_content_without_dropping_items():
    missing = (
        "input:cost_coverage",
        "input:sales_coverage",
        "input:staff_response",
        "input:date",
        "input:target",
        "input:grant_source",
        "input:human_decision",
    )
    candidate = ManagerNextActionCandidate(
        NextActionKind.REQUEST_MISSING_INPUT,
        ("evidence:actual",),
        None,
        {},
        "result:margin_assessment",
        "missing_input",
        "missing",
        missing,
        None,
        None,
    )
    answer = manager_review_answer(tuple((prepared(i), candidate) for i in range(20)))
    assert len(answer.encode()) <= 2000
    assert "20개" in answer and "20. 마진" in answer and "기준 날짜" in answer
