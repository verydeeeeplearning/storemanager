"""계획 수정은 읽은 계획에만 채택되고 취소된 단계의 늦은 판단은 쓰이지 않는다 (PLAN71 RT-01).

## 무엇을 확인하나

- 읽은 revision이 현재 head와 다르면 거절한다. 같은 revision에서 나온 두 수정 중 하나만 채택된다.
- 수정이 건드리지 않은 단계는 그대로 유지된다. 무관한 단계가 이 수정 때문에 멈추지 않는다.
- 같은 의미의 단계는 두 번 더하지 않는다. 의미가 바뀌면 옛 단계를 취소하고 새 단계를 더한다.
- 한도(한 번에 더하는 단계, 활성 단계 수)와 존재하지 않거나 이미 취소된 단계의 취소를 거절한다.
- 늦은 판단은 단계, generation, digest가 모두 현재와 같을 때만 쓴다.
"""

from dataclasses import replace
from uuid import uuid4

import pytest
from src.domain.entities.manager_derived_task import DerivedTaskRequest
from src.domain.entities.manager_plan_revision import (
    MAX_ACTIVE_STEPS,
    MAX_STEPS_ADDED,
    PlanChange,
    PlanRefusal,
    PlanState,
    PlanStep,
    StepState,
    decide_plan_adoption,
    step_digest,
    step_is_current,
)
from src.domain.errors import InvalidValue

GOAL = str(uuid4())


def request(summary="원두 마진 점검", feature="F05", conditions=("원가표 확인",)):
    return DerivedTaskRequest(feature, summary, tuple(conditions))


def step(summary="원두 마진 점검", *, revision=1, generation=1, state=StepState.ACTIVE, **changes):
    spec = request(summary)
    values = dict(
        step_id=str(uuid4()),
        task_id=str(uuid4()),
        child_case_id=str(uuid4()),
        digest=step_digest(spec),
        generation=generation,
        state=state,
        added_in=revision,
        cancelled_in=None if state is StepState.ACTIVE else revision + 1,
    )
    values.update(changes)
    return PlanStep(**values)


def plan(*steps, head=1):
    return PlanState(GOAL, head, tuple(steps))


# ── 읽은 계획에 대한 수정만 채택한다 ───────────────────────────────────────────────────────


def test_a_change_based_on_the_current_head_is_adopted_as_the_next_revision():
    base = plan(step("A"), head=1)
    decision = decide_plan_adoption(base, PlanChange(add=(request("B"),)), expected_revision=1)
    assert decision.adopted and decision.revision == 2 and decision.refusal is None
    assert decision.retained == (base.steps[0].step_id,) and decision.added == (request("B"),)


@pytest.mark.parametrize("expected", [0, 2, 9])
def test_a_change_based_on_another_revision_is_stale(expected):
    decision = decide_plan_adoption(
        plan(step("A"), head=1), PlanChange(add=(request("B"),)), expected_revision=expected
    )
    assert not decision.adopted and decision.refusal is PlanRefusal.STALE_PLAN
    assert decision.revision is None and decision.added == ()


def test_two_changes_from_the_same_head_cannot_both_be_current():
    """채택하면 head가 올라가므로, 같은 head에서 나온 두 번째 수정은 낡은 것이 된다."""
    base = plan(head=0)
    first = decide_plan_adoption(base, PlanChange(add=(request("A"),)), expected_revision=0)
    assert first.adopted
    after_first = plan(step("A", revision=1), head=first.revision)
    second = decide_plan_adoption(after_first, PlanChange(add=(request("B"),)), expected_revision=0)
    assert second.refusal is PlanRefusal.STALE_PLAN


def test_a_first_plan_starts_from_revision_zero():
    decision = decide_plan_adoption(
        plan(head=0), PlanChange(add=(request("A"),)), expected_revision=0
    )
    assert decision.adopted and decision.revision == 1 and decision.retained == ()


# ── 건드리지 않은 단계는 계속한다 ──────────────────────────────────────────────────────────


def test_untouched_steps_are_retained_and_only_the_named_step_is_cancelled():
    a, b, c = step("A"), step("B"), step("C")
    decision = decide_plan_adoption(
        plan(a, b, c), PlanChange(cancel=(b.step_id,), add=(request("D"),)), expected_revision=1
    )
    assert decision.adopted and decision.cancelled == (b.step_id,)
    assert decision.retained == (a.step_id, c.step_id)
    assert decision.added == (request("D"),)


def test_a_cancelled_step_is_not_among_the_retained_ones_and_earlier_cancelled_steps_stay_out():
    old = step("OLD", revision=1, state=StepState.CANCELLED, generation=2)
    live = step("LIVE", revision=2)
    decision = decide_plan_adoption(
        plan(old, live, head=2), PlanChange(add=(request("NEW"),)), expected_revision=2
    )
    assert decision.retained == (live.step_id,)


# ── 의미가 같은 단계는 두 번 더하지 않는다 ────────────────────────────────────────────────


def test_the_same_meaning_as_an_active_step_is_a_duplicate_even_when_reworded_only_by_spacing():
    held = step("원두 마진 점검")
    decision = decide_plan_adoption(
        plan(held), PlanChange(add=(request("원두 마진 점검"),)), expected_revision=1
    )
    assert decision.refusal is PlanRefusal.DUPLICATE_STEP


def test_the_same_meaning_added_twice_in_one_change_is_a_duplicate():
    decision = decide_plan_adoption(
        plan(head=0), PlanChange(add=(request("A"), request("A"))), expected_revision=0
    )
    assert decision.refusal is PlanRefusal.DUPLICATE_STEP


def test_a_step_cancelled_in_this_change_cannot_come_back_in_the_same_change():
    """같은 의미의 단계를 취소하고 다시 더하는 것은 수정이 아니라 유지여야 한다."""
    held = step("A")
    decision = decide_plan_adoption(
        plan(held), PlanChange(cancel=(held.step_id,), add=(request("A"),)), expected_revision=1
    )
    assert not decision.adopted and decision.refusal is PlanRefusal.DUPLICATE_STEP


def test_a_meaning_cancelled_in_an_earlier_revision_may_be_added_again():
    gone = step("A", revision=1, state=StepState.CANCELLED, generation=2)
    decision = decide_plan_adoption(
        plan(gone, head=2), PlanChange(add=(request("A"),)), expected_revision=2
    )
    assert decision.adopted


def test_the_digest_follows_the_meaning_not_the_object():
    assert step_digest(request("A")) == step_digest(request("A"))
    assert step_digest(request("A")) != step_digest(request("B"))
    assert step_digest(request("A")) != step_digest(request("A", feature="F06"))
    assert step_digest(request("A")) != step_digest(request("A", conditions=("다른 조건",)))


# ── 거절과 한도 ───────────────────────────────────────────────────────────────────────────


def test_an_empty_change_is_refused():
    decision = decide_plan_adoption(plan(step("A")), PlanChange(), expected_revision=1)
    assert decision.refusal is PlanRefusal.NO_CHANGE


def test_cancelling_an_unknown_step_is_refused():
    decision = decide_plan_adoption(
        plan(step("A")), PlanChange(cancel=(str(uuid4()),)), expected_revision=1
    )
    assert decision.refusal is PlanRefusal.UNKNOWN_STEP


def test_cancelling_an_already_cancelled_step_is_refused():
    gone = step("A", state=StepState.CANCELLED, generation=2)
    decision = decide_plan_adoption(
        plan(gone, step("B")), PlanChange(cancel=(gone.step_id,)), expected_revision=1
    )
    assert decision.refusal is PlanRefusal.STEP_NOT_ACTIVE


def test_one_change_adds_at_most_the_per_run_limit():
    adds = tuple(request(f"업무 {i}") for i in range(MAX_STEPS_ADDED + 1))
    decision = decide_plan_adoption(plan(head=0), PlanChange(add=adds), expected_revision=0)
    assert decision.refusal is PlanRefusal.TOO_MANY_ADDED


def test_the_plan_never_holds_more_active_steps_than_the_limit():
    full = plan(*(step(f"S{i}") for i in range(MAX_ACTIVE_STEPS)))
    decision = decide_plan_adoption(full, PlanChange(add=(request("추가"),)), expected_revision=1)
    assert decision.refusal is PlanRefusal.TOO_MANY_STEPS


def test_cancelling_makes_room_inside_the_same_change():
    steps = [step(f"S{i}") for i in range(MAX_ACTIVE_STEPS)]
    decision = decide_plan_adoption(
        plan(*steps),
        PlanChange(cancel=(steps[0].step_id,), add=(request("교체"),)),
        expected_revision=1,
    )
    assert decision.adopted and len(decision.retained) == MAX_ACTIVE_STEPS - 1


def test_a_change_cannot_name_one_step_twice_or_hold_a_foreign_object():
    held = step("A")
    with pytest.raises(InvalidValue):
        PlanChange(cancel=(held.step_id, held.step_id))
    with pytest.raises(InvalidValue):
        PlanChange(add=("A",))  # type: ignore[arg-type]
    with pytest.raises(InvalidValue):
        PlanChange(cancel=["not a tuple"])  # type: ignore[arg-type]


# ── 늦은 판단은 현재 단계에 대해서만 쓴다 ─────────────────────────────────────────────────


def test_a_late_judgement_is_usable_only_when_step_generation_and_digest_all_match():
    held = step("A")
    state = plan(held)
    assert step_is_current(state, step_id=held.step_id, generation=1, digest=held.digest)
    assert not step_is_current(state, step_id=held.step_id, generation=2, digest=held.digest)
    assert not step_is_current(state, step_id=held.step_id, generation=1, digest="0" * 64)
    assert not step_is_current(state, step_id=str(uuid4()), generation=1, digest=held.digest)


def test_a_judgement_about_a_cancelled_step_is_never_usable_even_with_the_old_generation():
    gone = step("A", state=StepState.CANCELLED, generation=2)
    state = plan(gone, head=2)
    for generation in (1, 2):
        assert not step_is_current(
            state, step_id=gone.step_id, generation=generation, digest=gone.digest
        )


def test_a_retained_step_keeps_its_generation_so_its_earlier_judgement_is_reusable():
    kept = step("A", generation=1)
    decision = decide_plan_adoption(
        plan(kept), PlanChange(add=(request("B"),)), expected_revision=1
    )
    assert kept.step_id in decision.retained
    after = plan(kept, step("B", revision=2), head=decision.revision)
    assert step_is_current(after, step_id=kept.step_id, generation=1, digest=kept.digest)


# ── 값 검증 ───────────────────────────────────────────────────────────────────────────────


def test_a_cancelled_step_names_its_revision_and_an_active_one_does_not():
    with pytest.raises(InvalidValue):
        replace(step("A"), state=StepState.CANCELLED, cancelled_in=None)
    with pytest.raises(InvalidValue):
        replace(step("A"), cancelled_in=2)


def test_step_ids_are_unique_within_a_plan():
    held = step("A")
    with pytest.raises(InvalidValue):
        PlanState(GOAL, 1, (held, held))
