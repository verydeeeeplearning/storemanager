# ruff: noqa: E501
"""목표의 성공 기준은 처음 고정한 뒤 에이전트가 완화할 수 없다 (PLAN71 R2, DEC-R03, REV-01/02).

## 무엇을 확인하나

- 점주가 말한 목표(주 지표)와 금지(방어 지표)는 기준에 그대로 남고, 에이전트가 만든 측정 방법과 보조
  지표는 구분된다. 보조 지표는 성공을 정하지 못한다.
- 에이전트는 측정 방법 서술과 보조 지표 추가만 고칠 수 있다. 지표 삭제, 기준값 완화, 기간 변경, 보조
  지표로 대체는 거절된다. 실패 뒤에도 마찬가지다.
- 점주의 명확한 목표 정정은 바로 적용되고 새 효력 시점을 갖는다. 이전 판과 이전 결과는 그대로 남는다.
- 판정은 실제 관측으로만 한다. 관측이 없으면 달성이 아니다. 늦은 자료 정정은 새 관측으로 반영한다.
- 실패 뒤 측정 방법이 바뀌었으면 점주가 확인하기 전에는 달성으로 표시하지 않는다.
"""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from src.domain.entities.manager_goal_criteria import (
    CriteriaRevisionProposal,
    CriterionOrigin,
    GoalCriteria,
    MetricDirection,
    MetricRole,
    ObservationWindow,
    OutcomeMetric,
    OutcomeObservation,
    OutcomeVerdict,
    Proposer,
    RevisionKind,
    RevisionRefusal,
    decide_criteria_revision,
    evaluate_outcome,
)
from src.domain.errors import InvalidValue

GOAL = str(uuid4())
NOW = datetime(2026, 10, 15, 9, 0, tzinfo=UTC)
START, END = date(2026, 10, 1), date(2026, 10, 31)


def stockout(**changes):
    values = dict(
        key="stockout_days",
        label="품절 일수",
        role=MetricRole.PRIMARY,
        origin=CriterionOrigin.OWNER_STATED,
        direction=MetricDirection.DECREASE_FROM_BASELINE,
        reference=Decimal("6"),
        definition="재고 원장에서 재고 0이 하루 종일 이어진 날 수",
    )
    values.update(changes)
    return OutcomeMetric(**values)


def waste(**changes):
    values = dict(
        key="waste_cost_krw",
        label="폐기 비용",
        role=MetricRole.GUARD,
        origin=CriterionOrigin.OWNER_STATED,
        direction=MetricDirection.NOT_INCREASE_FROM_BASELINE,
        reference=Decimal("120000"),
        definition="폐기 기록의 원가 합계",
    )
    values.update(changes)
    return OutcomeMetric(**values)


def helper(**changes):
    values = dict(
        key="order_lead_days",
        label="발주 소요일",
        role=MetricRole.AUXILIARY,
        origin=CriterionOrigin.AGENT_DEFINED,
        direction=MetricDirection.AT_MOST,
        reference=Decimal("2"),
        definition="발주부터 입고까지 평균 일수",
    )
    values.update(changes)
    return OutcomeMetric(**values)


def criteria(metrics=None, **changes):
    values = dict(
        goal_id=GOAL,
        version=1,
        statement="품절을 줄이고 폐기는 늘리지 마",
        metrics=tuple(metrics) if metrics is not None else (stockout(), waste()),
        window=ObservationWindow(START, END),
        effective_from=NOW,
        supersedes_version=None,
        revision_kind=None,
        reason="점주가 처음 말한 목표입니다.",
    )
    values.update(changes)
    return GoalCriteria(**values)


def observation(key, value, *, recorded_offset=0, source="ledger:inventory:1", on=END):
    return OutcomeObservation(
        metric_key=key,
        value=Decimal(str(value)),
        observed_on=on,
        recorded_at=NOW + timedelta(minutes=recorded_offset),
        source_ref=source,
    )


def proposal(kind, metrics, *, window=None, version=2, statement=None):
    base = criteria()
    return CriteriaRevisionProposal(
        kind=kind,
        proposed=replace(
            base,
            version=version,
            metrics=tuple(metrics),
            window=window or base.window,
            statement=statement or base.statement,
            supersedes_version=version - 1,
            revision_kind=kind,
            effective_from=NOW + timedelta(days=1),
            reason="기준을 고칩니다.",
        ),
    )


# ── 기준의 모양 ──────────────────────────────────────────────────────────────────────


def test_a_goal_needs_an_owner_stated_primary_metric():
    with pytest.raises(InvalidValue):
        criteria(metrics=[waste()])
    with pytest.raises(InvalidValue):
        criteria(metrics=[helper()])


def test_primary_and_guard_come_from_the_owner_and_auxiliary_from_the_agent():
    with pytest.raises(InvalidValue):
        criteria(metrics=[stockout(origin=CriterionOrigin.AGENT_DEFINED)])
    with pytest.raises(InvalidValue):
        criteria(metrics=[stockout(), helper(origin=CriterionOrigin.OWNER_STATED)])


def test_metric_keys_are_unique_and_the_window_is_ordered_and_bounded():
    with pytest.raises(InvalidValue):
        criteria(metrics=[stockout(), stockout(label="다른 이름")])
    with pytest.raises(InvalidValue):
        ObservationWindow(END, START)
    with pytest.raises(InvalidValue):
        ObservationWindow(START, START + timedelta(days=400))


def test_the_first_version_has_no_predecessor_and_later_versions_name_theirs():
    with pytest.raises(InvalidValue):
        criteria(version=1, supersedes_version=0)
    with pytest.raises(InvalidValue):
        criteria(version=2, supersedes_version=None, revision_kind=RevisionKind.AUXILIARY_GOAL)
    with pytest.raises(InvalidValue):
        criteria(version=2, supersedes_version=2, revision_kind=RevisionKind.AUXILIARY_GOAL)


# ── 에이전트가 고칠 수 있는 것 ───────────────────────────────────────────────────────


def test_an_agent_may_reword_how_a_metric_is_measured():
    current = criteria()
    reworded = stockout(definition="재고 원장에서 영업시간 중 재고 0이 된 날 수")
    decision = decide_criteria_revision(
        current,
        proposal(RevisionKind.MEASUREMENT_DEFINITION, [reworded, waste()]),
        proposer=Proposer.AGENT,
        now=NOW,
    )
    assert decision.applied and decision.refusal is None
    assert decision.criteria.version == 2 and decision.criteria.metrics[0] == reworded
    assert decision.preserved_version == 1


def test_an_agent_may_add_an_auxiliary_metric_but_not_make_it_decide_success():
    current = criteria()
    decision = decide_criteria_revision(
        current,
        proposal(RevisionKind.AUXILIARY_GOAL, [stockout(), waste(), helper()]),
        proposer=Proposer.AGENT,
        now=NOW,
    )
    assert decision.applied and len(decision.criteria.metrics) == 3
    verdict = evaluate_outcome(
        decision.criteria,
        [observation("stockout_days", 7), observation("waste_cost_krw", 100000)],
    )
    # 보조 지표에 관측이 없어도, 있어도, 주 지표가 못 채웠으면 달성이 아니다.
    assert verdict.verdict is OutcomeVerdict.NOT_ACHIEVED


@pytest.mark.parametrize(
    ("label", "metrics", "window"),
    [
        ("방어 지표 삭제", [stockout()], None),
        ("기준값 완화", [stockout(reference=Decimal("9")), waste()], None),
        (
            "방향 완화",
            [stockout(direction=MetricDirection.NOT_INCREASE_FROM_BASELINE), waste()],
            None,
        ),
        (
            "방어 지표를 보조로 강등",
            [stockout(), waste(role=MetricRole.AUXILIARY, origin=CriterionOrigin.AGENT_DEFINED)],
            None,
        ),
        ("기간 연장", [stockout(), waste()], ObservationWindow(START, END + timedelta(days=30))),
        ("기간 이동", [stockout(), waste()], ObservationWindow(START + timedelta(days=10), END)),
    ],
)
@pytest.mark.parametrize("kind", [RevisionKind.MEASUREMENT_DEFINITION, RevisionKind.AUXILIARY_GOAL])
def test_an_agent_cannot_weaken_the_goal_whatever_it_calls_the_change(label, metrics, window, kind):
    decision = decide_criteria_revision(
        criteria(),
        proposal(kind, metrics, window=window),
        proposer=Proposer.AGENT,
        now=NOW,
    )
    assert not decision.applied and decision.criteria is None, label
    assert decision.refusal in {
        RevisionRefusal.WEAKENS_GOAL,
        RevisionRefusal.CHANGE_DOES_NOT_MATCH_KIND,
    }


@pytest.mark.parametrize(
    "metrics",
    [
        [waste()],
        [stockout(role=MetricRole.AUXILIARY, origin=CriterionOrigin.AGENT_DEFINED), waste()],
    ],
    ids=["주 지표 삭제", "주 지표를 보조로 강등"],
)
def test_a_proposal_without_any_primary_metric_cannot_even_be_formed(metrics):
    """주 지표가 사라지는 개정은 거절 이전에 만들어지지 않는다. 목표는 비어 있을 수 없다."""
    with pytest.raises(InvalidValue):
        proposal(RevisionKind.AUXILIARY_GOAL, metrics)


def test_an_agent_cannot_claim_to_be_the_owner_correcting_the_goal():
    decision = decide_criteria_revision(
        criteria(),
        proposal(RevisionKind.OWNER_GOAL_CORRECTION, [stockout(reference=Decimal("9")), waste()]),
        proposer=Proposer.AGENT,
        now=NOW,
    )
    assert not decision.applied and decision.refusal is RevisionRefusal.AGENT_MAY_NOT_CHANGE_GOAL


def test_a_revision_must_follow_the_current_version_and_actually_change_something():
    current = criteria()
    stale = decide_criteria_revision(
        current,
        proposal(
            RevisionKind.MEASUREMENT_DEFINITION,
            [stockout(definition="다른 정의"), waste()],
            version=3,
        ),
        proposer=Proposer.AGENT,
        now=NOW,
    )
    assert stale.refusal is RevisionRefusal.STALE_VERSION
    same = decide_criteria_revision(
        current,
        proposal(RevisionKind.MEASUREMENT_DEFINITION, [stockout(), waste()]),
        proposer=Proposer.AGENT,
        now=NOW,
    )
    assert same.refusal is RevisionRefusal.NOT_A_REVISION


# ── 점주의 명확한 정정 ───────────────────────────────────────────────────────────────


def test_an_owner_correction_applies_at_once_with_a_new_effective_time_and_keeps_the_old_version():
    current = criteria()
    corrected = [stockout(reference=Decimal("3")), waste(reference=Decimal("150000"))]
    window = ObservationWindow(START, END + timedelta(days=30))
    decision = decide_criteria_revision(
        current,
        proposal(RevisionKind.OWNER_GOAL_CORRECTION, corrected, window=window),
        proposer=Proposer.OWNER,
        now=NOW,
    )
    assert decision.applied
    assert decision.criteria.version == 2 and decision.criteria.window == window
    assert decision.criteria.effective_from == NOW, "정정은 지금부터 효력이 있다"
    assert decision.preserved_version == 1
    assert current.version == 1 and current.metrics[0].reference == Decimal("6")


def test_an_owner_correction_still_has_to_be_a_valid_goal():
    with pytest.raises(InvalidValue):
        # 주 지표 없는 기준은 만들어지지 않는다. 점주도 목표를 비울 수 없다.
        decision_input = proposal(RevisionKind.OWNER_GOAL_CORRECTION, [waste()])
        decide_criteria_revision(criteria(), decision_input, proposer=Proposer.OWNER, now=NOW)


# ── 판정 ────────────────────────────────────────────────────────────────────────────


def test_a_goal_without_observations_is_not_achieved():
    result = evaluate_outcome(criteria(), [])
    assert result.verdict is OutcomeVerdict.NOT_OBSERVED
    assert set(result.unobserved) == {"stockout_days", "waste_cost_krw"}


def test_a_missing_guard_observation_blocks_achievement_even_if_the_primary_improved():
    result = evaluate_outcome(criteria(), [observation("stockout_days", 2)])
    assert result.verdict is OutcomeVerdict.NOT_OBSERVED
    assert result.unobserved == ("waste_cost_krw",)


def test_primary_and_guard_must_both_hold():
    achieved = evaluate_outcome(
        criteria(), [observation("stockout_days", 2), observation("waste_cost_krw", 110000)]
    )
    assert achieved.verdict is OutcomeVerdict.ACHIEVED and achieved.failed == ()
    worse_waste = evaluate_outcome(
        criteria(), [observation("stockout_days", 2), observation("waste_cost_krw", 130000)]
    )
    assert worse_waste.verdict is OutcomeVerdict.NOT_ACHIEVED
    assert worse_waste.failed == ("waste_cost_krw",)
    not_better = evaluate_outcome(
        criteria(), [observation("stockout_days", 6), observation("waste_cost_krw", 100000)]
    )
    assert not_better.verdict is OutcomeVerdict.NOT_ACHIEVED
    assert not_better.failed == ("stockout_days",)


@pytest.mark.parametrize(
    ("direction", "reference", "value", "ok"),
    [
        (MetricDirection.DECREASE_FROM_BASELINE, "6", "5", True),
        (MetricDirection.DECREASE_FROM_BASELINE, "6", "6", False),
        (MetricDirection.NOT_INCREASE_FROM_BASELINE, "6", "6", True),
        (MetricDirection.NOT_INCREASE_FROM_BASELINE, "6", "7", False),
        (MetricDirection.AT_LEAST, "10", "10", True),
        (MetricDirection.AT_LEAST, "10", "9", False),
        (MetricDirection.AT_MOST, "10", "10", True),
        (MetricDirection.AT_MOST, "10", "11", False),
    ],
)
def test_each_direction_compares_against_its_reference(direction, reference, value, ok):
    metric = stockout(direction=direction, reference=Decimal(reference))
    result = evaluate_outcome(criteria(metrics=[metric]), [observation("stockout_days", value)])
    assert (result.verdict is OutcomeVerdict.ACHIEVED) is ok


def test_observations_outside_the_window_do_not_count():
    early = observation("stockout_days", 1, on=START - timedelta(days=1))
    late = observation("stockout_days", 1, on=END + timedelta(days=1))
    result = evaluate_outcome(criteria(metrics=[stockout()]), [early, late])
    assert result.verdict is OutcomeVerdict.NOT_OBSERVED


def test_a_late_correction_replaces_the_earlier_value_and_both_stay_on_record():
    first = observation("stockout_days", 2, source="pos:import:1")
    corrected = observation("stockout_days", 7, recorded_offset=60, source="pos:import:2")
    before = evaluate_outcome(criteria(metrics=[stockout()]), [first])
    after = evaluate_outcome(criteria(metrics=[stockout()]), [first, corrected])
    assert before.verdict is OutcomeVerdict.ACHIEVED
    assert after.verdict is OutcomeVerdict.NOT_ACHIEVED
    assert after.used["stockout_days"].source_ref == "pos:import:2"


def test_an_observation_without_a_source_cannot_exist():
    with pytest.raises(InvalidValue):
        observation("stockout_days", 1, source="  ")


# ── 실패 뒤 측정 방법 변경 ──────────────────────────────────────────────────────────


def test_a_measurement_changed_after_a_failure_is_not_shown_as_achieved_until_the_owner_confirms():
    current = criteria(metrics=[stockout()])
    failed = evaluate_outcome(current, [observation("stockout_days", 7)])
    assert failed.verdict is OutcomeVerdict.NOT_ACHIEVED
    revised = replace(
        current,
        version=2,
        supersedes_version=1,
        revision_kind=RevisionKind.MEASUREMENT_DEFINITION,
        metrics=(stockout(definition="영업시간 중 재고 0이 된 날 수"),),
    )
    gamed = evaluate_outcome(
        revised,
        [observation("stockout_days", 2, recorded_offset=5)],
        earlier_verdicts=(failed.verdict,),
    )
    assert gamed.verdict is OutcomeVerdict.NEEDS_OWNER_CONFIRMATION
    confirmed = evaluate_outcome(
        revised,
        [observation("stockout_days", 2, recorded_offset=5)],
        earlier_verdicts=(failed.verdict,),
        owner_confirmed_measurement=True,
    )
    assert confirmed.verdict is OutcomeVerdict.ACHIEVED


def test_an_owner_correction_after_a_failure_is_not_held_for_confirmation():
    current = criteria(metrics=[stockout()])
    failed = evaluate_outcome(current, [observation("stockout_days", 7)])
    corrected = replace(
        current,
        version=2,
        supersedes_version=1,
        revision_kind=RevisionKind.OWNER_GOAL_CORRECTION,
        metrics=(stockout(reference=Decimal("8")),),
    )
    result = evaluate_outcome(
        corrected, [observation("stockout_days", 7)], earlier_verdicts=(failed.verdict,)
    )
    assert result.verdict is OutcomeVerdict.ACHIEVED
