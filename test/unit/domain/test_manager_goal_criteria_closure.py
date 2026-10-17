# ruff: noqa: E501
"""목표 기준 규칙을 변이 점검이 가리킨 경계까지 고정한다 (PLAN71 R2, DEC-R03, REV-01/02).

## 무엇을 확인하나

- 거절은 사유까지 정확하다. 점주가 정한 것을 건드리는 개정은 개정 종류와 관계없이 `weakens_goal`이고,
  종류와 내용이 어긋난 개정만 `change_does_not_match_kind`이다.
- 다른 목표의 판이나 번호가 어긋난 판은 오래된 판으로 거절한다.
- 문장만 바뀐 개정도 변화로 센다. 점주가 하면 적용되고 에이전트가 하면 거절된다.
- 목표에 없는 지표의 관측은 판정에 쓰이지 않는다.
- 실패한 적이 없으면 측정 방법을 고친 일이 점주 확인 요구로 이어지지 않는다.
"""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from src.domain.entities.manager_goal_criteria import (
    CriteriaRevisionProposal,
    CriterionOrigin,
    MetricDirection,
    MetricRole,
    ObservationWindow,
    OutcomeVerdict,
    Proposer,
    RevisionKind,
    RevisionRefusal,
    decide_criteria_revision,
    evaluate_outcome,
)

from test.unit.domain.test_manager_goal_criteria import (
    END,
    NOW,
    START,
    criteria,
    helper,
    observation,
    proposal,
    stockout,
    waste,
)

AGENT = Proposer.AGENT
KINDS = [RevisionKind.MEASUREMENT_DEFINITION, RevisionKind.AUXILIARY_GOAL]


def decide(current, kind, metrics, *, who=AGENT, **options):
    return decide_criteria_revision(
        current, proposal(kind, metrics, **options), proposer=who, now=NOW
    )


# ── 점주가 정한 것을 건드리면 종류와 관계없이 목표를 약화시키는 개정이다 ─────────────────


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    ("label", "metrics", "options"),
    [
        ("방어 지표 삭제", [stockout()], {}),
        ("기준값 완화", [stockout(reference=Decimal("9")), waste()], {}),
        (
            "방향 완화",
            [stockout(direction=MetricDirection.NOT_INCREASE_FROM_BASELINE), waste()],
            {},
        ),
        (
            "방어 지표를 보조로 강등",
            [stockout(), waste(role=MetricRole.AUXILIARY, origin=CriterionOrigin.AGENT_DEFINED)],
            {},
        ),
        (
            "기간 연장",
            [stockout(), waste()],
            {"window": ObservationWindow(START, END + timedelta(days=30))},
        ),
        ("문장만 변경", [stockout(), waste()], {"statement": "품절은 신경 쓰지 마"}),
    ],
)
def test_touching_what_the_owner_set_is_always_weakening_the_goal(kind, label, metrics, options):
    decision = decide(criteria(), kind, metrics, **options)
    assert not decision.applied and decision.refusal is RevisionRefusal.WEAKENS_GOAL, label


@pytest.mark.parametrize("kind", KINDS)
def test_adding_a_metric_beside_the_owners_ones_does_not_weaken_the_goal_by_itself(kind):
    """보조 지표 추가는 점주가 정한 것을 건드리지 않는다. 거절되더라도 종류가 어긋나서다."""
    decision = decide(criteria(), kind, [stockout(), waste(), helper()])
    if kind is RevisionKind.AUXILIARY_GOAL:
        assert decision.applied
    else:
        assert decision.refusal is RevisionRefusal.CHANGE_DOES_NOT_MATCH_KIND


def test_removing_a_deciding_metric_is_weakening_even_when_the_proposal_stays_valid():
    two_primaries = criteria(
        metrics=[
            stockout(),
            stockout(key="gross_margin", label="매출 총이익", reference=Decimal("3")),
        ]
    )
    kept = [stockout()]
    for kind in KINDS:
        decision = decide(two_primaries, kind, kept)
        assert decision.refusal is RevisionRefusal.WEAKENS_GOAL


# ── 종류와 내용이 어긋난 개정 ──────────────────────────────────────────────────────────


def with_helper():
    return criteria(metrics=[stockout(), waste(), helper()])


def test_an_auxiliary_goal_revision_only_adds_auxiliary_metrics():
    new_primary = stockout(key="gross_margin", label="매출 총이익", reference=Decimal("3"))
    decision = decide(criteria(), RevisionKind.AUXILIARY_GOAL, [stockout(), waste(), new_primary])
    assert not decision.applied and decision.refusal is RevisionRefusal.CHANGE_DOES_NOT_MATCH_KIND
    new_guard = waste(key="spoilage", label="폐기 건수", reference=Decimal("30"))
    decision = decide(criteria(), RevisionKind.AUXILIARY_GOAL, [stockout(), waste(), new_guard])
    assert not decision.applied and decision.refusal is RevisionRefusal.CHANGE_DOES_NOT_MATCH_KIND


def test_an_auxiliary_goal_revision_cannot_change_or_remove_an_existing_auxiliary_metric():
    changed = decide(
        with_helper(),
        RevisionKind.AUXILIARY_GOAL,
        [stockout(), waste(), helper(reference=Decimal("9"))],
    )
    assert not changed.applied and changed.refusal is RevisionRefusal.CHANGE_DOES_NOT_MATCH_KIND
    removed = decide(with_helper(), RevisionKind.AUXILIARY_GOAL, [stockout(), waste()])
    assert not removed.applied and removed.refusal is RevisionRefusal.CHANGE_DOES_NOT_MATCH_KIND


def test_a_measurement_revision_rewords_an_auxiliary_metric_but_cannot_move_its_reference():
    reworded = decide(
        with_helper(),
        RevisionKind.MEASUREMENT_DEFINITION,
        [stockout(), waste(), helper(definition="발주 확정부터 입고 확인까지 평균 일수")],
    )
    assert reworded.applied
    moved = decide(
        with_helper(),
        RevisionKind.MEASUREMENT_DEFINITION,
        [stockout(), waste(), helper(reference=Decimal("9"))],
    )
    assert not moved.applied and moved.refusal is RevisionRefusal.CHANGE_DOES_NOT_MATCH_KIND
    removed = decide(with_helper(), RevisionKind.MEASUREMENT_DEFINITION, [stockout(), waste()])
    assert not removed.applied and removed.refusal is RevisionRefusal.CHANGE_DOES_NOT_MATCH_KIND


def test_a_measurement_revision_is_only_wording_for_the_metrics_the_owner_set():
    """서술과 이름 말고는 어느 것도 못 바꾼다. 방향, 기준값, 역할이 함께 바뀌면 약화다."""
    for changes in (
        {"definition": "새 서술", "reference": Decimal("9")},
        {"definition": "새 서술", "direction": MetricDirection.AT_LEAST},
        {"label": "새 이름", "reference": Decimal("9")},
    ):
        decision = decide(
            criteria(), RevisionKind.MEASUREMENT_DEFINITION, [stockout(**changes), waste()]
        )
        assert decision.refusal is RevisionRefusal.WEAKENS_GOAL, changes
    renamed = decide(
        criteria(),
        RevisionKind.MEASUREMENT_DEFINITION,
        [stockout(label="품절한 날", definition="새 서술"), waste()],
    )
    assert renamed.applied and renamed.criteria.metrics[0].label == "품절한 날"


def test_rewording_what_the_owner_set_under_another_kind_is_weakening_not_a_kind_mismatch():
    """서술만 바꿔도 측정 방법 변경이라는 이름을 달지 않으면, 약화로 거절하며 종류 불일치가 아니다."""
    decision = decide(
        criteria(),
        RevisionKind.AUXILIARY_GOAL,
        [stockout(label="품절한 날", definition="새 서술"), waste()],
    )
    assert not decision.applied
    assert decision.refusal is RevisionRefusal.WEAKENS_GOAL


# ── 번호와 목표가 맞지 않는 판 ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("proposer", [Proposer.AGENT, Proposer.OWNER])
def test_a_version_of_another_goal_or_with_a_skipped_number_is_stale(proposer):
    base = proposal(RevisionKind.MEASUREMENT_DEFINITION, [stockout(definition="새 서술"), waste()])
    other_goal = CriteriaRevisionProposal(base.kind, replace(base.proposed, goal_id=str(uuid4())))
    skipped = CriteriaRevisionProposal(
        base.kind, replace(base.proposed, version=3, supersedes_version=2)
    )
    for stale in (other_goal, skipped):
        decision = decide_criteria_revision(criteria(), stale, proposer=proposer, now=NOW)
        assert not decision.applied and decision.refusal is RevisionRefusal.STALE_VERSION


# ── 문장만 바뀐 개정도 변화다 ──────────────────────────────────────────────────────────


def test_the_owner_may_correct_only_the_statement_and_it_applies():
    decision = decide(
        criteria(),
        RevisionKind.OWNER_GOAL_CORRECTION,
        [stockout(), waste()],
        who=Proposer.OWNER,
        statement="품절을 줄이고 폐기는 늘리지 않는 것이 목표입니다",
    )
    assert decision.applied
    assert decision.criteria.statement == "품절을 줄이고 폐기는 늘리지 않는 것이 목표입니다"
    assert decision.criteria.effective_from == NOW


def test_the_owner_may_correct_only_the_window_and_it_applies():
    longer = ObservationWindow(START, END + timedelta(days=30))
    decision = decide(
        criteria(),
        RevisionKind.OWNER_GOAL_CORRECTION,
        [stockout(), waste()],
        who=Proposer.OWNER,
        window=longer,
    )
    assert decision.applied and decision.criteria.window == longer


# ── 판정 ───────────────────────────────────────────────────────────────────────────────


def test_an_observation_of_a_metric_that_is_not_in_the_criteria_is_never_used():
    result = evaluate_outcome(
        criteria(),
        [
            observation("stockout_days", 2),
            observation("waste_cost_krw", 100000),
            observation("ghost_metric", 1),
        ],
    )
    assert result.verdict is OutcomeVerdict.ACHIEVED
    assert set(result.used) == {"stockout_days", "waste_cost_krw"}


@pytest.mark.parametrize(
    "earlier", [(), (OutcomeVerdict.NOT_OBSERVED,), (OutcomeVerdict.ACHIEVED,)]
)
def test_rewording_the_measurement_is_not_suspect_unless_a_failure_came_first(earlier):
    revised = replace(
        criteria(metrics=[stockout()]),
        version=2,
        supersedes_version=1,
        revision_kind=RevisionKind.MEASUREMENT_DEFINITION,
        metrics=(stockout(definition="영업시간 중 재고 0이 된 날 수"),),
    )
    result = evaluate_outcome(revised, [observation("stockout_days", 2)], earlier_verdicts=earlier)
    assert result.verdict is OutcomeVerdict.ACHIEVED


def test_only_a_measurement_revision_after_the_failure_needs_the_owners_confirmation():
    base = criteria(metrics=[stockout()])
    seen = [observation("stockout_days", 2)]
    failed = (OutcomeVerdict.NOT_ACHIEVED,)
    for kind, expected in (
        (RevisionKind.MEASUREMENT_DEFINITION, OutcomeVerdict.NEEDS_OWNER_CONFIRMATION),
        (RevisionKind.AUXILIARY_GOAL, OutcomeVerdict.ACHIEVED),
        (RevisionKind.OWNER_GOAL_CORRECTION, OutcomeVerdict.ACHIEVED),
    ):
        revised = replace(base, version=2, supersedes_version=1, revision_kind=kind)
        result = evaluate_outcome(revised, seen, earlier_verdicts=failed)
        assert result.verdict is expected, kind
    # The kinds since the failure decide, not only the latest version.
    result = evaluate_outcome(
        revised,
        seen,
        earlier_verdicts=failed,
        revision_kinds_since_failure=[
            RevisionKind.MEASUREMENT_DEFINITION,
            RevisionKind.AUXILIARY_GOAL,
        ],
    )
    assert result.verdict is OutcomeVerdict.NEEDS_OWNER_CONFIRMATION
    quiet = evaluate_outcome(
        revised, seen, earlier_verdicts=failed, revision_kinds_since_failure=[]
    )
    assert quiet.verdict is OutcomeVerdict.ACHIEVED
