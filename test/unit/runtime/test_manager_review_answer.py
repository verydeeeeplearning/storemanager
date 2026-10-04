"""Review wording cannot turn model summaries or completion candidates into work receipts."""

from types import SimpleNamespace

import pytest
from src.domain.entities.manager_intelligence import ManagerNextActionCandidate
from src.domain.entities.manager_next_action import NextActionKind
from src.domain.errors import InvalidValue
from src.infrastructure.runtime.manager_review_answer import (
    manager_mixed_answer,
    manager_review_answer,
)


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


def item_result(index, reason, missing=()):
    return SimpleNamespace(item_index=index, reason_code=reason, missing_inputs=missing)


def review_candidate():
    return ManagerNextActionCandidate(
        NextActionKind.PROPOSE_ACTION,
        ("evidence:actual",),
        None,
        {},
        "result:margin_assessment",
        "review_needed",
        "observed",
        (),
        None,
        None,
    )


def test_mixed_answer_numbers_every_item_in_message_order_without_accepting_work():
    answer = manager_mixed_answer(
        ((prepared(1), review_candidate()),),
        (item_result(0, "target_required", ("input:target",)), item_result(2, "unsupported")),
    )
    lines = answer.splitlines()
    assert lines[0] == "요청 3개 중 검토할 업무 계획 1개를 준비했어요."
    assert lines[1].startswith("1. 어떤 대상인지") and lines[2] == "2. 마진: 계획 검토 필요"
    assert lines[3].startswith("3. 지원 범위 밖")
    assert "접수했" not in answer and "완료" not in answer


def test_answer_only_message_says_nothing_was_handed_over():
    answer = manager_mixed_answer(
        (), (item_result(0, "evidence_required", ("input:sales_coverage",)),)
    )
    assert "지금 맡길 업무는 없어요" in answer and "판매 자료" in answer
    assert "검토함" not in answer


@pytest.mark.parametrize(
    ("plans", "results"),
    [
        ((), ()),
        ((), (item_result(1, "unsupported"),)),
        ((), (item_result(0, "unsupported"), item_result(0, "unsupported"))),
    ],
)
def test_mixed_answer_requires_every_item_exactly_once(plans, results):
    with pytest.raises(InvalidValue):
        manager_mixed_answer(plans, results)


def test_twenty_question_items_with_every_missing_input_fit_retained_content():
    every = (
        "input:cost_coverage",
        "input:sales_coverage",
        "input:staff_response",
        "input:date",
        "input:target",
        "input:grant_source",
        "input:human_decision",
    )
    answer = manager_mixed_answer(
        (), tuple(item_result(i, "evidence_required", every) for i in range(20))
    )
    assert len(answer.encode()) <= 2000
    assert "20. 질문에 답하려면" in answer and "결정할 내용" in answer


def test_every_item_reason_has_a_line_that_claims_no_work():
    """M1 gate: an ownerless item says it is not connected yet, never that it was handled."""
    from typing import get_args

    from src.domain.entities.manager_message_item_result import ItemResultReason

    for reason in get_args(ItemResultReason):
        missing = ("input:target",) if reason == "target_required" else ()
        answer = manager_mixed_answer((), (item_result(0, reason, missing),))
        assert "접수했" not in answer and "완료" not in answer
    ownerless = manager_mixed_answer((), (item_result(0, "owner_not_wired"),))
    assert "아직 연결되지 않아" in ownerless
