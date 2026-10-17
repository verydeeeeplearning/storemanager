"""파생 업무(PLAN71 R2, RM-02)의 도메인 규칙.

운영 run이 현재 위임 안에서 새 업무를 열 수 있는지, 얼마나 열 수 있는지를 정하는 순수한 규칙이다.
저장, 현재 권한 검사, 잠금은 영속 계층의 일이다.
"""

import pytest
from src.domain.entities.manager_derived_task import (
    DERIVED_TASK_CASE_SOURCE_TYPE,
    MAX_TASKS_PER_RUN,
    MAX_TASKS_PER_STORE_DAY,
    DerivedTaskRefusal,
    DerivedTaskRequest,
    decide_derived_task,
    derived_case_id,
    derived_source_ref,
    derived_task_id,
)
from src.domain.errors import InvalidValue
from src.domain.services.standing_acceptance import FeatureDelegation

TENANT = "11111111-1111-4111-8111-111111111111"
RUN = "22222222-2222-4222-8222-222222222222"
POLICY = "delegation-policy:33333333-3333-4333-8333-333333333333:v2"
DIGEST = "sha256:" + "a" * 64


def test_inventory_target_requires_f07_and_machine_verified_completion():
    req = DerivedTaskRequest("F07", "기록된 입고 배정", inventory_demand_id=RUN)
    assert req.inventory_demand_id == RUN
    with pytest.raises(InvalidValue):
        DerivedTaskRequest("F05", "다른 기능", inventory_demand_id=RUN)
    with pytest.raises(InvalidValue):
        DerivedTaskRequest("F07", "입고 배정", ("점주 확인",), inventory_demand_id=RUN)
    with pytest.raises(InvalidValue):
        DerivedTaskRequest("F07", "입고 배정", inventory_demand_id="not-a-uuid")


def request(**changes):
    values = {
        "feature_id": "F05",
        "work_summary": "원두 마진 점검",
        "completion_conditions": ("마진율 계산 결과 기록",),
    }
    values.update(changes)
    return DerivedTaskRequest(**values)


def delegation(allowed=("accept_margin_work",), forbidden=(), feature="F05"):
    return FeatureDelegation(feature, tuple(allowed), tuple(forbidden), (POLICY,), DIGEST)


def decide(req=None, **changes):
    values = {
        "parent_source_type": "manager_morning_check",
        "opened_in_run": 0,
        "opened_in_store_today": 0,
        "delegation": delegation(),
    }
    values.update(changes)
    return decide_derived_task(req or request(), **values)


# --- 식별자 ------------------------------------------------------------------------


def test_the_same_tool_call_always_names_the_same_task():
    first = derived_task_id(TENANT, RUN, "call-1")
    assert first == derived_task_id(TENANT, RUN, "call-1")
    assert first != derived_task_id(TENANT, RUN, "call-2")
    other_run = "44444444-4444-4444-8444-444444444444"
    assert first != derived_task_id(TENANT, other_run, "call-1")


def test_the_child_case_and_its_source_ref_follow_from_the_task():
    task = derived_task_id(TENANT, RUN, "call-1")
    assert derived_case_id(task) == derived_case_id(task)
    assert derived_case_id(task) != task
    assert derived_source_ref(task) == f"derived-task:{task}"
    assert DERIVED_TASK_CASE_SOURCE_TYPE == "manager_derived_task"


@pytest.mark.parametrize("bad", ["", "not-a-uuid"])
def test_identifiers_require_canonical_uuids(bad):
    with pytest.raises(InvalidValue):
        derived_task_id(bad, RUN, "call-1")
    with pytest.raises(InvalidValue):
        derived_task_id(TENANT, bad, "call-1")


def test_a_tool_call_identity_is_required_and_bounded():
    for bad in ("", "   ", "x" * 201):
        with pytest.raises(InvalidValue):
            derived_task_id(TENANT, RUN, bad)


# --- 요청의 모양 -------------------------------------------------------------------


def test_a_request_needs_a_bounded_summary():
    for bad in ("", "   ", "가" * 301):
        with pytest.raises(InvalidValue):
            request(work_summary=bad)
    assert request(work_summary="가" * 300).work_summary == "가" * 300


def test_a_request_keeps_at_most_eight_bounded_unique_conditions():
    assert request(completion_conditions=()).completion_conditions == ()
    with pytest.raises(InvalidValue):
        request(completion_conditions=tuple(f"조건 {n}" for n in range(9)))
    with pytest.raises(InvalidValue):
        request(completion_conditions=("",))
    with pytest.raises(InvalidValue):
        request(completion_conditions=("가" * 201,))
    with pytest.raises(InvalidValue):
        request(completion_conditions=("같은 조건", "같은 조건"))


def test_a_request_names_its_feature_as_text():
    for bad in ("", None, 5):
        with pytest.raises(InvalidValue):
            request(feature_id=bad)


# --- 열 수 있는가 ------------------------------------------------------------------


def test_a_delegated_feature_opens_and_keeps_the_delegation_it_relied_on():
    decision = decide()
    assert decision.opened is True
    assert decision.refusal is None
    assert decision.action == "accept_margin_work"
    assert decision.delegation == delegation()


def test_an_undelegated_feature_does_not_open_and_says_why():
    decision = decide(delegation=delegation(allowed=()))
    assert decision.opened is False
    assert decision.refusal is DerivedTaskRefusal.NOT_DELEGATED
    assert decision.action is None


def test_a_missing_delegation_reading_is_not_delegated():
    assert decide(delegation=None).refusal is DerivedTaskRefusal.NOT_DELEGATED


def test_a_prohibition_wins_over_a_grant():
    both = delegation(allowed=("accept_margin_work",), forbidden=("accept_margin_work",))
    assert decide(delegation=both).refusal is DerivedTaskRefusal.PROHIBITED


def test_another_features_delegation_does_not_open_this_feature():
    schedule_only = delegation(allowed=("accept_schedule_work",), feature="F03")
    assert decide(delegation=schedule_only).refusal is DerivedTaskRefusal.NOT_DELEGATED


def test_an_unsupported_feature_is_refused_before_any_delegation_is_read():
    decision = decide(request(feature_id="F99"), delegation=None)
    assert decision.refusal is DerivedTaskRefusal.UNSUPPORTED_FEATURE


@pytest.mark.parametrize("feature", ["F03", "F05", "F06"])
def test_each_supported_feature_needs_its_own_action(feature):
    action = {
        "F03": "accept_schedule_work",
        "F05": "accept_margin_work",
        "F06": "accept_grant_work",
    }[feature]
    decision = decide(
        request(feature_id=feature), delegation=delegation(allowed=(action,), feature=feature)
    )
    assert decision.opened is True
    assert decision.action == action


# --- 한도와 연쇄 -------------------------------------------------------------------


def test_a_derived_task_cannot_open_another_derived_task():
    decision = decide(parent_source_type=DERIVED_TASK_CASE_SOURCE_TYPE)
    assert decision.refusal is DerivedTaskRefusal.NESTED


def test_one_run_opens_at_most_its_limit():
    assert decide(opened_in_run=MAX_TASKS_PER_RUN - 1).opened is True
    assert decide(opened_in_run=MAX_TASKS_PER_RUN).refusal is DerivedTaskRefusal.RUN_LIMIT


def test_one_store_opens_at_most_its_daily_limit():
    assert decide(opened_in_store_today=MAX_TASKS_PER_STORE_DAY - 1).opened is True
    refused = decide(opened_in_store_today=MAX_TASKS_PER_STORE_DAY)
    assert refused.refusal is DerivedTaskRefusal.STORE_DAY_LIMIT


def test_a_limit_never_hides_a_missing_delegation():
    decision = decide(delegation=delegation(allowed=()), opened_in_run=MAX_TASKS_PER_RUN)
    assert decision.refusal is DerivedTaskRefusal.NOT_DELEGATED


def test_counts_must_be_non_negative_integers():
    for field in ("opened_in_run", "opened_in_store_today"):
        for bad in (-1, 1.5, True):
            with pytest.raises(InvalidValue):
                decide(**{field: bad})
