# ruff: noqa: E501
"""하나의 수요를 여러 행동이 중복으로 채우지 못한다 (PLAN71 R3, RT-02, REV-05/06).

## 무엇을 확인하나

- 결과가 불명인 공급 예정량도 수량을 점유해서, 다른 공급자 주문이나 지점 이동이 같은 부족분을
  다시 채우지 못한다. 풀어 주면 같은 양을 새 행동이 채울 수 있다.
- 필요 시점 뒤에 도착하는 공급은 이 수요에 붙지 않고, 다른 날의 수요에는 따로 붙는다.
- 일부만 도착하면 받은 양만 충족이다. 풀어 준 양에 늦게 도착한 성공은 초과 수령으로 남고
  수요를 두 번 채우지 않는다.
- 허용한 초과량 안에서는 병행 대안을 둘 수 있다.
- 결원은 같은 규칙에서 인원 수량이다. 가용성 문의에 대한 답은 할당이 아니고, 한 자리에 두 번째
  수락은 거절된다. 충족은 실제로 받은 양(출근)으로만 센다.
- 같은 행동의 재전송은 같은 할당이고, 같은 행동이 다른 내용으로 오면 충돌이다.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from src.domain.entities.demand_allocation import (
    MAX_QUANTITY,
    Allocation,
    AllocationRefusal,
    AllocationRequest,
    AllocationState,
    Demand,
    DemandKind,
    confirm_allocation,
    decide_allocation,
    receive_allocation,
    release_allocation,
)
from src.domain.errors import InvalidValue

NOON = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)
D = Decimal


def demand(quantity="10", *, surplus="0", kind=DemandKind.INVENTORY, until=None, **changes):
    values = dict(
        demand_id=str(uuid4()),
        kind=kind,
        subject="원두 1kg",
        needed_from=NOON,
        needed_until=until or NOON + timedelta(hours=6),
        quantity=D(quantity),
        allowed_surplus=D(surplus),
    )
    return Demand(**(values | changes))


def ask(source, quantity, *, at=None, allocation_id=None):
    return AllocationRequest(
        allocation_id or str(uuid4()), source, D(quantity), at or NOON + timedelta(hours=2)
    )


def allocate(value, source, quantity, **kw):
    decision = decide_allocation(value, ask(source, quantity, **kw))
    assert decision.allocated, decision.refusal
    return decision.demand, decision.allocation


def test_partial_arrival_does_not_invent_acceptance_of_the_unreceived_balance():
    value, order = allocate(demand(), "unknown-order", "7")
    partial = receive_allocation(value, order.allocation_id, D(2))
    assert partial.demand.received == D(2)
    assert partial.demand.potential_pending == D(5)
    assert partial.demand.confirmed_pending == 0
    confirmed = confirm_allocation(partial.demand, order.allocation_id)
    assert confirmed.demand.confirmed_pending == D(5)


# ── 결과를 모르는 주문도 수량을 점유한다 ────────────────────────────────────────────────


def test_an_order_whose_result_is_unknown_still_occupies_the_shortage():
    value, order_a = allocate(demand("10"), "order:A", "10")
    assert order_a.state is AllocationState.POTENTIAL
    assert value.occupied == D(10) and value.unmet == D(0) and not value.fulfilled
    other = decide_allocation(value, ask("order:B", "10"))
    assert not other.allocated and other.refusal is AllocationRefusal.OVER_ALLOCATED
    assert other.room == D(0) and other.demand == value


def test_a_rejected_order_frees_the_shortage_for_another_supplier():
    value, order_a = allocate(demand("10"), "order:A", "10")
    freed = release_allocation(value, order_a.allocation_id)
    assert freed.applied and freed.demand.occupied == D(0) and freed.demand.unmet == D(10)
    again, order_b = allocate(freed.demand, "order:B", "10")
    assert again.occupied == D(10) and order_b.state is AllocationState.POTENTIAL


def test_only_the_unmet_part_can_be_filled_by_another_action():
    value, _ = allocate(demand("10"), "order:A", "6")
    assert value.unmet == D(4)
    too_much = decide_allocation(value, ask("transfer:store2", "5"))
    assert too_much.refusal is AllocationRefusal.OVER_ALLOCATED and too_much.room == D(4)
    value, _ = allocate(value, "transfer:store2", "4")
    assert value.unmet == D(0) and value.occupied == D(10)


# ── 늦은 성공과 부분 도착이 같은 수요를 두 번 채우지 않는다 ────────────────────────────


def test_a_late_success_of_a_released_order_is_surplus_and_never_double_counted():
    value, order_a = allocate(demand("10"), "order:A", "10")
    value = release_allocation(value, order_a.allocation_id).demand  # 시간 초과로 포기했다.
    value, order_b = allocate(value, "order:B", "10")
    value = receive_allocation(value, order_b.allocation_id, D(10)).demand
    assert value.received == D(10) and value.fulfilled
    late = receive_allocation(value, order_a.allocation_id, D(10))
    assert not late.applied and late.refusal is AllocationRefusal.ALREADY_SETTLED
    assert late.surplus_received == D(10) and late.demand == value
    assert value.received == D(10), "늦게 온 A의 성공은 충족에 더해지지 않는다"


def test_a_partial_arrival_counts_only_what_arrived_and_the_rest_can_be_released_and_refilled():
    value, order_a = allocate(demand("10"), "order:A", "10")
    value = confirm_allocation(value, order_a.allocation_id).demand
    arrived = receive_allocation(value, order_a.allocation_id, D(6))
    assert arrived.applied and arrived.surplus_received == D(0)
    value = arrived.demand
    assert value.received == D(6) and not value.fulfilled
    assert value.confirmed_pending == D(4) and value.occupied == D(10)
    value = release_allocation(value, order_a.allocation_id).demand  # 공급자가 남은 4개는 취소했다.
    assert value.occupied == D(6) and value.unmet == D(4)
    value, order_c = allocate(value, "order:C", "4")
    value = receive_allocation(value, order_c.allocation_id, D(4)).demand
    assert value.fulfilled and value.received == D(10)


def test_more_than_the_expected_quantity_arrives_as_counted_part_plus_surplus():
    value, order_a = allocate(demand("10"), "order:A", "10")
    result = receive_allocation(value, order_a.allocation_id, D(12))
    assert result.applied and result.allocation.received == D(10)
    assert result.surplus_received == D(2) and result.demand.fulfilled
    again = receive_allocation(result.demand, order_a.allocation_id, D(1))
    assert not again.applied and again.surplus_received == D(1)


def test_a_release_cannot_exceed_what_is_still_expected():
    value, order_a = allocate(demand("10"), "order:A", "10")
    value = receive_allocation(value, order_a.allocation_id, D(6)).demand
    too_much = release_allocation(value, order_a.allocation_id, D(5))
    assert too_much.refusal is AllocationRefusal.EXCEEDS_ALLOCATION
    partial = release_allocation(value, order_a.allocation_id, D(1))
    assert partial.applied and partial.allocation.pending == D(3)
    settled = release_allocation(
        receive_allocation(value, order_a.allocation_id, D(4)).demand, order_a.allocation_id
    )
    assert settled.refusal is AllocationRefusal.ALREADY_SETTLED


# ── 시점 ────────────────────────────────────────────────────────────────────────────────


def test_supply_that_arrives_after_the_need_does_not_fill_it_but_fills_the_next_days_need():
    today = demand("10", until=NOON + timedelta(hours=6))
    the_day_after = demand(
        "10", needed_from=NOON + timedelta(days=2), until=NOON + timedelta(days=2, hours=6)
    )
    late_supply = ask("order:A", "10", at=NOON + timedelta(days=2, hours=1))
    refused = decide_allocation(today, late_supply)
    assert refused.refusal is AllocationRefusal.NOT_IN_TIME and refused.demand == today
    assert decide_allocation(the_day_after, late_supply).allocated
    # 오늘 수요를 같은 시간대 공급이 채웠다고 해서 모레 수요가 줄지 않는다.
    value, _ = allocate(today, "order:B", "10")
    assert value.unmet == D(0) and the_day_after.unmet == D(10)


def test_supply_arriving_exactly_at_the_deadline_still_counts():
    value = demand("10")
    assert decide_allocation(value, ask("order:A", "10", at=value.needed_until)).allocated
    assert not decide_allocation(
        value, ask("order:A", "10", at=value.needed_until + timedelta(seconds=1))
    ).allocated


# ── 허용한 초과량 ───────────────────────────────────────────────────────────────────────


def test_a_parallel_alternative_is_possible_only_inside_the_allowed_surplus():
    value, _ = allocate(demand("10", surplus="2"), "order:A", "10")
    assert value.unmet == D(0) and value.room == D(2)
    value, _ = allocate(value, "order:B", "2")
    assert value.occupied == D(12) and value.room == D(0)
    refused = decide_allocation(value, ask("order:C", "1"))
    assert refused.refusal is AllocationRefusal.OVER_ALLOCATED
    # 초과량은 미충족분으로 세지 않는다.
    assert value.unmet == D(0)


# ── 결원: 같은 규칙에서 인원 수량이다 ──────────────────────────────────────────────────


def staffing(headcount="1"):
    return demand(headcount, kind=DemandKind.STAFFING, subject="홀 직원")


def test_two_candidates_accepting_the_same_single_vacancy_fill_it_once():
    value = staffing("1")
    first = decide_allocation(value, ask("reply:kim", "1"))
    assert first.allocated
    second = decide_allocation(first.demand, ask("reply:lee", "1"))
    assert second.refusal is AllocationRefusal.OVER_ALLOCATED and second.room == D(0)


def test_a_reply_that_only_says_available_is_not_an_allocation_and_fills_nothing():
    value = staffing("2")
    assert value.occupied == D(0) and value.unmet == D(2) and not value.fulfilled
    value, kim = allocate(value, "reply:kim", "1")
    # 수락 예정만으로는 출근하지 않았다. 확정되어도 받은 양이 아니다.
    value = confirm_allocation(value, kim.allocation_id).demand
    assert value.confirmed_pending == D(1) and value.received == D(0) and not value.fulfilled
    value = receive_allocation(value, kim.allocation_id, D(1)).demand
    assert value.received == D(1) and not value.fulfilled
    value, lee = allocate(value, "reply:lee", "1")
    value = receive_allocation(value, lee.allocation_id, D(1)).demand
    assert value.fulfilled


def test_a_candidate_who_withdraws_frees_the_place_for_the_next_one():
    value, kim = allocate(staffing("1"), "reply:kim", "1")
    assert not decide_allocation(value, ask("reply:lee", "1")).allocated
    value = release_allocation(value, kim.allocation_id).demand
    assert decide_allocation(value, ask("reply:lee", "1")).allocated


# ── 재전송과 충돌 ───────────────────────────────────────────────────────────────────────


def test_the_same_action_sent_again_is_the_same_allocation():
    value = demand("10")
    request = ask("order:A", "5")
    first = decide_allocation(value, request)
    again = decide_allocation(first.demand, request)
    assert again.allocated and again.replayed and again.allocation == first.allocation
    assert again.demand == first.demand and again.demand.occupied == D(5)


@pytest.mark.parametrize(
    "changes",
    [
        {"quantity": D(4)},
        {"available_at": NOON + timedelta(hours=3)},
        {"allocation_id": str(uuid4())},
    ],
    ids=["수량", "도착 시점", "할당 ID"],
)
def test_the_same_action_with_other_content_is_a_conflict(changes):
    value = demand("10")
    request = ask("order:A", "5")
    first = decide_allocation(value, request)
    conflict = decide_allocation(first.demand, replace(request, **changes))
    assert not conflict.allocated and conflict.refusal is AllocationRefusal.CONFLICTING_SOURCE
    assert conflict.demand.occupied == D(5)


# ── 모르는 할당과 모양 ─────────────────────────────────────────────────────────────────


def test_updates_on_an_unknown_allocation_are_refused_and_change_nothing():
    value, _ = allocate(demand("10"), "order:A", "10")
    ghost = str(uuid4())
    for result in (
        confirm_allocation(value, ghost),
        receive_allocation(value, ghost, D(1)),
        release_allocation(value, ghost),
    ):
        assert not result.applied and result.refusal is AllocationRefusal.UNKNOWN_ALLOCATION
        assert result.demand == value


def test_a_settled_allocation_cannot_be_confirmed_again():
    value, order = allocate(demand("10"), "order:A", "10")
    value = release_allocation(value, order.allocation_id).demand
    assert (
        confirm_allocation(value, order.allocation_id).refusal is AllocationRefusal.ALREADY_SETTLED
    )


def test_shapes_are_validated():
    with pytest.raises(InvalidValue):
        demand("0")
    with pytest.raises(InvalidValue):
        demand("-1")
    with pytest.raises(InvalidValue):
        demand("10", surplus="-1")
    with pytest.raises(InvalidValue):
        demand(str(MAX_QUANTITY + 1))
    with pytest.raises(InvalidValue):
        demand("NaN")
    with pytest.raises(InvalidValue):
        replace(demand("10"), quantity=10)
    with pytest.raises(InvalidValue):
        demand(subject=" ")
    with pytest.raises(InvalidValue):
        demand(kind="inventory")
    with pytest.raises(InvalidValue):
        demand(needed_from=datetime(2026, 10, 15, 12))
    with pytest.raises(InvalidValue):
        demand(until=NOON - timedelta(seconds=1))
    with pytest.raises(InvalidValue):
        ask("order:A", "0")
    with pytest.raises(InvalidValue):
        ask(" ", "1")
    with pytest.raises(InvalidValue):
        receive_allocation(demand("10"), str(uuid4()), D(0))


def test_a_fully_released_reference_is_not_replayed_as_a_live_claim():
    """풀어 준 참조를 같은 내용으로 다시 보내면 점유한 것처럼 답하지 않고, 새 참조를 요구한다."""
    value, order = allocate(demand("10"), "order:A", "4")
    released = release_allocation(value, order.allocation_id)
    assert released.applied and released.demand.occupied == D(0)
    again = decide_allocation(
        released.demand,
        AllocationRequest(order.allocation_id, "order:A", D(4), order.available_at),
    )
    assert not again.allocated and again.refusal is AllocationRefusal.SOURCE_RELEASED
    assert again.demand == released.demand and not again.replayed


def test_a_partly_released_reference_is_still_a_live_claim_when_replayed():
    value, order = allocate(demand("10"), "order:A", "4")
    partly = release_allocation(value, order.allocation_id, D(1))
    again = decide_allocation(
        partly.demand,
        AllocationRequest(order.allocation_id, "order:A", D(4), order.available_at),
    )
    assert again.allocated and again.replayed and again.allocation.released == D(1)


def test_the_limits_of_the_allowed_range_are_inside_it():
    assert demand(str(MAX_QUANTITY)).quantity == MAX_QUANTITY
    assert demand("10", surplus=str(MAX_QUANTITY)).allowed_surplus == MAX_QUANTITY
    instant = demand("10", until=NOON)
    assert instant.needed_from == instant.needed_until


def test_full_receipt_confirms_the_allocation_without_an_unreceived_balance():
    value, order = allocate(demand("10"), "order:A", "6")
    assert order.state is AllocationState.POTENTIAL
    update = receive_allocation(value, order.allocation_id, D(6))
    assert update.applied and update.allocation.state is AllocationState.CONFIRMED
    assert update.demand.allocation(order.allocation_id).state is AllocationState.CONFIRMED


def test_a_demand_cannot_hold_more_than_it_allows_or_the_same_source_twice():
    one = Allocation(str(uuid4()), "order:A", D(8), NOON, AllocationState.POTENTIAL)
    two = Allocation(str(uuid4()), "order:B", D(8), NOON, AllocationState.POTENTIAL)
    with pytest.raises(InvalidValue, match="more than the demand"):
        demand("10", allocations=(one, two))
    with pytest.raises(InvalidValue, match="identified once"):
        demand("20", allocations=(one, replace(two, source_ref="order:A")))
    with pytest.raises(InvalidValue, match="identified once"):
        demand("20", allocations=(one, replace(two, allocation_id=one.allocation_id)))
    with pytest.raises(InvalidValue, match="cannot exceed"):
        Allocation(str(uuid4()), "order:C", D(5), NOON, AllocationState.POTENTIAL, D(3), D(3))
    with pytest.raises(InvalidValue):
        Allocation(str(uuid4()), "order:C", D(5), NOON, "potential")


def test_the_quantity_views_add_up():
    value, a = allocate(demand("10"), "order:A", "5")
    value, b = allocate(value, "order:B", "3")
    value = confirm_allocation(value, a.allocation_id).demand
    value = receive_allocation(value, a.allocation_id, D(2)).demand
    value = release_allocation(value, b.allocation_id, D(1)).demand
    assert value.occupied == D(7) and value.received == D(2)
    assert value.confirmed_pending == D(3) and value.potential_pending == D(2)
    assert value.unmet == D(3) and value.room == D(3)
    assert value.allocation(a.allocation_id).pending == D(3)
    assert value.allocation(str(uuid4())) is None
