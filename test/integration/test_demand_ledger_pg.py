# ruff: noqa: E501
"""수요 할당 장부는 같은 수요를 여러 행동이 중복으로 채우지 못하게 한다 (PLAN71 R3, RT-02, REV-05/06).

## 무엇을 확인하나

- 같은 참조로 수요를 다시 열면 같은 수요이고, 내용이 다르면 계약 충돌이다.
- 점유한 합이 수요와 허용 초과량의 합을 넘으면 새 할당을 거절하고, 거절한 호출은 아무것도 쓰지 않는다.
- 결과를 알 수 없는 할당도 수량을 점유한다. 받은 양과 풀어 준 양은 따로 세고, 풀어 준 만큼만 자리가 난다.
- 풀어 준 할당에 늦게 도착한 성공은 충족으로 세지 않고 초과 수령으로만 돌려준다.
- 같은 수요를 동시에 채우려는 두 호출 중 하나만 점유한다.
- 응용 판단을 우회해도 데이터베이스가 초과 점유, 늦은 공급, 줄어드는 값, 삭제를 거절한다.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import psycopg.errors
import pytest
from psycopg.rows import dict_row
from src.domain.entities.demand_allocation import (
    AllocationRefusal,
    AllocationState,
    DemandKind,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence import demand_ledger as ledger_module
from src.infrastructure.persistence.demand_ledger import (
    DemandLedgerSql,
    LedgerWriter,
    PostgresDemandLedger,
)
from src.infrastructure.persistence.manager_agent_operational_sources import (
    bind_operational_actor,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_goal_plan_guards_pg import (
    two_case_plan_side as two_case_plan_side,
)
from test.integration.test_manager_goal_plan_pg import plan_side as plan_side

pytestmark = pytest.mark.integration

LEDGER_TABLES = ("manager_demands", "manager_demand_allocations")


def now():
    return datetime.now(UTC)


def open_demand(side, ledger, ref="vacancy:v1", quantity="10", surplus="0", **changes):
    values = {
        "kind": DemandKind.INVENTORY,
        "subject": "우유 1L",
        "source_ref": ref,
        "needed_from": now(),
        "needed_until": now() + timedelta(days=2),
        "quantity": Decimal(quantity),
        "allowed_surplus": Decimal(surplus),
    }
    values.update(changes)
    return ledger.open_demand(side.ctx, **values)


def allocate(side, ledger, demand, ref, quantity, available_in_hours=6):
    return ledger.allocate(
        side.ctx,
        demand.demand_id,
        source_ref=ref,
        quantity=Decimal(quantity),
        available_at=now() + timedelta(hours=available_in_hours),
    )


@pytest.fixture
def ledger(plan_side):
    return PostgresDemandLedger(plan_side.derived)


def rows(side, table):
    return side.env["admin"].execute(f"SELECT * FROM {table} ORDER BY created_at").fetchall()


def counts(side):
    return {table: len(rows(side, table)) for table in LEDGER_TABLES}


def occupied(side, demand_id):
    return (
        side.env["admin"]
        .execute(
            "SELECT COALESCE(sum(quantity-released),0) AS n FROM manager_demand_allocations "
            "WHERE demand_id=%s",
            (demand_id,),
        )
        .fetchone()["n"]
    )


# ── 수요 ───────────────────────────────────────────────────────────────────────────────


def test_the_same_reference_opens_the_same_demand_and_other_content_is_a_conflict(
    plan_side, ledger
):
    first = open_demand(plan_side, ledger)
    again = open_demand(
        plan_side, ledger, needed_from=first.needed_from, needed_until=first.needed_until
    )
    assert again.demand_id == first.demand_id and again.quantity == Decimal("10")
    assert counts(plan_side)["manager_demands"] == 1
    with pytest.raises(ManagerContractConflict):
        open_demand(
            plan_side,
            ledger,
            quantity="12",
            needed_from=first.needed_from,
            needed_until=first.needed_until,
        )
    assert counts(plan_side)["manager_demands"] == 1


@pytest.mark.parametrize(
    ("what", "changes"),
    [
        ("대상 이름", {"subject": "두유 1L"}),
        ("필요 시작", {"needed_from_shift": timedelta(hours=1)}),
        ("필요 종료", {"needed_until_shift": timedelta(hours=1)}),
        ("수량", {"quantity": "11"}),
        ("허용 초과량", {"surplus": "1"}),
    ],
)
def test_any_changed_content_under_the_same_reference_is_a_conflict(
    plan_side, ledger, what, changes
):
    first = open_demand(plan_side, ledger)
    changes = dict(changes)
    if "needed_from_shift" in changes:
        changes["needed_from"] = first.needed_from + changes.pop("needed_from_shift")
    else:
        changes["needed_from"] = first.needed_from
    if "needed_until_shift" in changes:
        changes["needed_until"] = first.needed_until + changes.pop("needed_until_shift")
    else:
        changes["needed_until"] = first.needed_until
    with pytest.raises(ManagerContractConflict):
        open_demand(plan_side, ledger, **changes)
    assert counts(plan_side)["manager_demands"] == 1, what


def test_a_demand_of_another_reference_or_kind_is_another_demand(plan_side, ledger):
    first = open_demand(plan_side, ledger)
    other_ref = open_demand(plan_side, ledger, ref="vacancy:v2")
    other_kind = open_demand(plan_side, ledger, kind=DemandKind.STAFFING)
    assert len({first.demand_id, other_ref.demand_id, other_kind.demand_id}) == 3
    assert ledger.read(plan_side.ctx, first.demand_id).demand_id == first.demand_id
    assert ledger.read(plan_side.ctx, "00000000-0000-4000-8000-000000000000") is None


# ── 할당과 점유 ────────────────────────────────────────────────────────────────────────


def test_allocations_fill_the_demand_and_its_surplus_and_nothing_more(plan_side, ledger):
    demand = open_demand(plan_side, ledger, quantity="10", surplus="2")
    for ref, quantity in (("a", "6"), ("b", "4"), ("c", "2")):
        assert allocate(plan_side, ledger, demand, ref, quantity).allocated, ref
    before = counts(plan_side)
    refused = allocate(plan_side, ledger, demand, "d", "1")
    assert not refused.allocated and refused.refusal is AllocationRefusal.OVER_ALLOCATED
    assert refused.room == Decimal("0")
    assert counts(plan_side) == before and occupied(plan_side, demand.demand_id) == Decimal("12")


def test_a_refusal_names_the_room_that_is_left_and_the_smaller_amount_fits(plan_side, ledger):
    demand = open_demand(plan_side, ledger, quantity="10")
    assert allocate(plan_side, ledger, demand, "a", "7").allocated
    refused = allocate(plan_side, ledger, demand, "b", "5")
    assert refused.refusal is AllocationRefusal.OVER_ALLOCATED and refused.room == Decimal("3")
    assert allocate(plan_side, ledger, demand, "b2", "3").allocated


def test_an_allocation_whose_result_is_unknown_still_occupies_its_quantity(plan_side, ledger):
    demand = open_demand(plan_side, ledger, quantity="5")
    decision = allocate(plan_side, ledger, demand, "pending-order", "5")
    assert decision.allocation.state is AllocationState.POTENTIAL
    held = ledger.read(plan_side.ctx, demand.demand_id)
    assert held.unmet == Decimal("0") and held.received == Decimal("0")
    assert (
        allocate(plan_side, ledger, demand, "second", "1").refusal
        is AllocationRefusal.OVER_ALLOCATED
    )


def test_a_resent_allocation_is_the_same_row_and_other_content_for_the_reference_conflicts(
    plan_side, ledger
):
    demand = open_demand(plan_side, ledger)
    available = now() + timedelta(hours=6)
    first = ledger.allocate(
        plan_side.ctx,
        demand.demand_id,
        source_ref="r1",
        quantity=Decimal("4"),
        available_at=available,
    )
    again = ledger.allocate(
        plan_side.ctx,
        demand.demand_id,
        source_ref="r1",
        quantity=Decimal("4"),
        available_at=available,
    )
    assert first.allocated and not first.replayed
    assert again.allocated and again.replayed
    assert again.allocation.allocation_id == first.allocation.allocation_id
    assert counts(plan_side)["manager_demand_allocations"] == 1
    changed = ledger.allocate(
        plan_side.ctx,
        demand.demand_id,
        source_ref="r1",
        quantity=Decimal("5"),
        available_at=available,
    )
    assert changed.refusal is AllocationRefusal.CONFLICTING_SOURCE
    assert occupied(plan_side, demand.demand_id) == Decimal("4")


def test_supply_that_arrives_after_the_deadline_does_not_fill_the_demand(plan_side, ledger):
    demand = open_demand(plan_side, ledger, needed_until=now() + timedelta(hours=3))
    late = allocate(plan_side, ledger, demand, "late", "2", available_in_hours=5)
    assert late.refusal is AllocationRefusal.NOT_IN_TIME
    assert counts(plan_side)["manager_demand_allocations"] == 0
    assert ledger.read(plan_side.ctx, demand.demand_id).unmet == Decimal("10")


def test_an_unknown_demand_cannot_receive_an_allocation(plan_side, ledger):
    with pytest.raises(PermissionDenied):
        ledger.allocate(
            plan_side.ctx,
            "00000000-0000-4000-8000-000000000000",
            source_ref="x",
            quantity=Decimal("1"),
            available_at=now() + timedelta(hours=1),
        )
    assert counts(plan_side)["manager_demand_allocations"] == 0


# ── 확정, 도착, 해제 ───────────────────────────────────────────────────────────────────


def test_confirming_changes_the_state_and_not_the_occupied_quantity(plan_side, ledger):
    demand = open_demand(plan_side, ledger)
    item = allocate(plan_side, ledger, demand, "a", "4").allocation
    update = ledger.confirm(plan_side.ctx, demand.demand_id, item.allocation_id)
    assert update.applied and update.allocation.state is AllocationState.CONFIRMED
    assert occupied(plan_side, demand.demand_id) == Decimal("4")
    stored = rows(plan_side, "manager_demand_allocations")[0]
    assert stored["state"] == "confirmed" and stored["received"] == 0 and stored["released"] == 0


def test_received_and_released_are_counted_apart_and_only_released_quantity_frees_room(
    plan_side, ledger
):
    demand = open_demand(plan_side, ledger, quantity="10")
    item = allocate(plan_side, ledger, demand, "a", "6").allocation
    received = ledger.receive(plan_side.ctx, demand.demand_id, item.allocation_id, Decimal("4"))
    assert received.applied and received.allocation.received == Decimal("4")
    assert received.surplus_received == Decimal("0")
    assert allocate(plan_side, ledger, demand, "b", "5").refusal is AllocationRefusal.OVER_ALLOCATED
    released = ledger.release(plan_side.ctx, demand.demand_id, item.allocation_id)
    assert released.applied and released.allocation.released == Decimal("2")
    assert occupied(plan_side, demand.demand_id) == Decimal("4")
    assert allocate(plan_side, ledger, demand, "b", "6").allocated


def test_a_late_success_on_a_released_allocation_is_surplus_and_never_fills_the_demand_twice(
    plan_side, ledger
):
    demand = open_demand(plan_side, ledger, quantity="5")
    item = allocate(plan_side, ledger, demand, "a", "5").allocation
    assert ledger.release(plan_side.ctx, demand.demand_id, item.allocation_id).applied
    replacement = allocate(plan_side, ledger, demand, "b", "5").allocation
    assert ledger.receive(
        plan_side.ctx, demand.demand_id, replacement.allocation_id, Decimal("5")
    ).applied
    late = ledger.receive(plan_side.ctx, demand.demand_id, item.allocation_id, Decimal("5"))
    assert not late.applied and late.refusal is AllocationRefusal.ALREADY_SETTLED
    assert late.surplus_received == Decimal("5")
    held = ledger.read(plan_side.ctx, demand.demand_id)
    assert held.received == Decimal("5") and held.fulfilled


def test_more_than_the_planned_quantity_arriving_counts_only_the_planned_part(plan_side, ledger):
    demand = open_demand(plan_side, ledger, quantity="10")
    item = allocate(plan_side, ledger, demand, "a", "3").allocation
    update = ledger.receive(plan_side.ctx, demand.demand_id, item.allocation_id, Decimal("5"))
    assert update.applied and update.allocation.received == Decimal("3")
    assert update.surplus_received == Decimal("2")
    assert rows(plan_side, "manager_demand_allocations")[0]["received"] == Decimal("3")


def test_releasing_more_than_is_pending_or_a_settled_allocation_is_refused(plan_side, ledger):
    demand = open_demand(plan_side, ledger)
    item = allocate(plan_side, ledger, demand, "a", "4").allocation
    too_much = ledger.release(plan_side.ctx, demand.demand_id, item.allocation_id, Decimal("5"))
    assert too_much.refusal is AllocationRefusal.EXCEEDS_ALLOCATION
    assert ledger.receive(plan_side.ctx, demand.demand_id, item.allocation_id, Decimal("4")).applied
    assert (
        ledger.release(plan_side.ctx, demand.demand_id, item.allocation_id).refusal
        is AllocationRefusal.ALREADY_SETTLED
    )
    assert (
        ledger.confirm(plan_side.ctx, demand.demand_id, item.allocation_id).refusal
        is AllocationRefusal.ALREADY_SETTLED
    )
    assert (
        ledger.release(
            plan_side.ctx, demand.demand_id, "00000000-0000-4000-8000-000000000000"
        ).refusal
        is AllocationRefusal.UNKNOWN_ALLOCATION
    )


def test_a_released_reference_cannot_be_sent_again_as_a_live_claim(plan_side, ledger):
    demand = open_demand(plan_side, ledger, quantity="5")
    available = now() + timedelta(hours=6)
    first = ledger.allocate(
        plan_side.ctx,
        demand.demand_id,
        source_ref="a",
        quantity=Decimal("5"),
        available_at=available,
    )
    assert ledger.release(plan_side.ctx, demand.demand_id, first.allocation.allocation_id).applied
    assert allocate(plan_side, ledger, demand, "b", "5").allocated
    again = ledger.allocate(
        plan_side.ctx,
        demand.demand_id,
        source_ref="a",
        quantity=Decimal("5"),
        available_at=available,
    )
    assert not again.allocated and again.refusal is AllocationRefusal.SOURCE_RELEASED
    assert occupied(plan_side, demand.demand_id) == Decimal("5")
    assert counts(plan_side)["manager_demand_allocations"] == 2


# ── 동시에 채우려는 호출 ───────────────────────────────────────────────────────────────


def test_two_calls_that_fill_the_same_demand_at_once_leave_exactly_one_allocation(
    plan_side, ledger
):
    demand = open_demand(plan_side, ledger, quantity="10")
    barrier = threading.Barrier(2)

    def attempt(label):
        barrier.wait()
        return allocate(plan_side, ledger, demand, label, "6")

    with ThreadPoolExecutor(2) as pool:
        results = [
            f.result(timeout=60) for f in [pool.submit(attempt, "X"), pool.submit(attempt, "Y")]
        ]
    winners = [r for r in results if r.allocated]
    losers = [r for r in results if not r.allocated]
    assert len(winners) == 1 and len(losers) == 1
    assert losers[0].refusal is AllocationRefusal.OVER_ALLOCATED
    assert occupied(plan_side, demand.demand_id) == Decimal("6")
    assert counts(plan_side)["manager_demand_allocations"] == 1


# ── 응용 판단을 우회해도 데이터베이스가 지킨다 ──────────────────────────────────────────


def raw_insert(  # noqa: PLR0913
    side,
    demand_id,
    *,
    ref,
    quantity,
    available_at,
    state="potential",
    received=0,
    released=0,
    actor=None,
    run="current",
):
    access = side.sources.resolve_access(side.ctx)
    run_id = side.ctx.identity.run_id if run == "current" else run
    with side.env["app"]() as conn, conn.transaction():
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            bind_operational_actor(
                cur, access, str(side.ctx.identity.store_id), side.sources._metadata
            )
            cur.execute(
                "INSERT INTO manager_demand_allocations(tenant_id,demand_id,allocation_id,store_id,"
                "source_ref,quantity,available_at,state,received,released,created_by_actor_id,"
                "created_by_run_id,created_at,updated_at) "
                "VALUES (%s,%s,gen_random_uuid(),%s,%s,%s,%s,%s,%s,%s,%s,%s,now(),now())",
                (
                    access.tenant_id,
                    demand_id,
                    str(side.ctx.identity.store_id),
                    ref,
                    quantity,
                    available_at,
                    state,
                    received,
                    released,
                    actor or access.actor_id,
                    run_id,
                ),
            )


@pytest.mark.security
def test_the_database_refuses_an_allocation_beyond_the_demand_even_without_the_adapter(
    plan_side, ledger
):
    demand = open_demand(plan_side, ledger, quantity="10")
    assert allocate(plan_side, ledger, demand, "a", "8").allocated
    before = counts(plan_side)
    with pytest.raises(psycopg.errors.CheckViolation, match="occupy more"):
        raw_insert(
            plan_side,
            demand.demand_id,
            ref="forged",
            quantity=3,
            available_at=now() + timedelta(hours=1),
        )
    assert counts(plan_side) == before and occupied(plan_side, demand.demand_id) == Decimal("8")


@pytest.mark.security
def test_the_database_refuses_late_supply_and_a_new_allocation_that_is_not_untouched(
    plan_side, ledger
):
    demand = open_demand(plan_side, ledger, needed_until=now() + timedelta(hours=3))
    before = counts(plan_side)
    with pytest.raises(psycopg.errors.CheckViolation, match="after the deadline"):
        raw_insert(
            plan_side,
            demand.demand_id,
            ref="late",
            quantity=1,
            available_at=now() + timedelta(hours=9),
        )
    with pytest.raises(psycopg.errors.CheckViolation, match="untouched"):
        raw_insert(
            plan_side,
            demand.demand_id,
            ref="pre-received",
            quantity=2,
            available_at=now() + timedelta(hours=1),
            received=1,
        )
    with pytest.raises(psycopg.errors.CheckViolation, match="untouched"):
        raw_insert(
            plan_side,
            demand.demand_id,
            ref="pre-confirmed",
            quantity=2,
            available_at=now() + timedelta(hours=1),
            state="confirmed",
        )
    assert counts(plan_side) == before


def test_a_signed_in_owner_without_a_run_may_claim_but_only_in_their_own_name(plan_side, ledger):
    """결원 선정 API처럼 점주나 점장이 직접 누른 요청은 run 없이 쓰되 로그인한 담당자 이름이어야 한다."""
    demand = open_demand(plan_side, ledger, quantity="10")
    raw_insert(
        plan_side,
        demand.demand_id,
        ref="by-hand",
        quantity=2,
        available_at=now() + timedelta(hours=1),
        run=None,
    )
    stored = [
        row
        for row in rows(plan_side, "manager_demand_allocations")
        if row["source_ref"] == "by-hand"
    ][0]
    assert stored["created_by_run_id"] is None and stored["created_by_actor_id"]
    with pytest.raises(psycopg.errors.Error, match="signed-in owner session"):
        raw_insert(
            plan_side,
            demand.demand_id,
            ref="in-someone-elses-name",
            quantity=1,
            available_at=now() + timedelta(hours=1),
            run=None,
            actor="another-owner",
        )
    assert occupied(plan_side, demand.demand_id) == Decimal("2")


def raw_demand(side, *, ref, actor=None):
    access = side.sources.resolve_access(side.ctx)
    with side.env["app"]() as conn, conn.transaction():
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            bind_operational_actor(
                cur, access, str(side.ctx.identity.store_id), side.sources._metadata
            )
            cur.execute(
                "INSERT INTO manager_demands(tenant_id,demand_id,store_id,kind,subject,source_ref,"
                "needed_from,needed_until,quantity,allowed_surplus,opened_by_actor_id,"
                "opened_by_run_id,created_at) VALUES (%s,gen_random_uuid(),%s,'inventory','x',%s,"
                "now(),now()+interval '1 day',1,0,%s,%s,now())",
                (
                    access.tenant_id,
                    str(side.ctx.identity.store_id),
                    ref,
                    actor or access.actor_id,
                    side.ctx.identity.run_id,
                ),
            )


@pytest.mark.security
def test_the_database_refuses_a_demand_opened_in_another_owners_name(plan_side, ledger):
    before = counts(plan_side)
    with pytest.raises(psycopg.errors.Error, match="current owner session"):
        raw_demand(plan_side, ref="forged-name", actor="another-owner")
    assert counts(plan_side) == before
    raw_demand(plan_side, ref="own-name")
    assert counts(plan_side)["manager_demands"] == before["manager_demands"] + 1


@pytest.mark.security
def test_the_database_refuses_a_write_in_the_name_of_a_run_that_was_asked_to_stop(
    plan_side, ledger
):
    demand = open_demand(plan_side, ledger)
    before = counts(plan_side)
    plan_side.env["admin"].execute(
        "UPDATE graph_runs SET stop_requested_at=now(),stop_reason='owner_stop',"
        "stop_requested_by='owner',stop_requested_run_version=0 WHERE run_id=%s",
        (plan_side.ctx.identity.run_id,),
    )
    with pytest.raises(psycopg.errors.Error, match="live run"):
        raw_demand(plan_side, ref="from-a-stopped-run")
    with pytest.raises(psycopg.errors.Error, match="live run"):
        raw_insert(
            plan_side,
            demand.demand_id,
            ref="from-a-stopped-run",
            quantity=1,
            available_at=now() + timedelta(hours=1),
        )
    assert counts(plan_side) == before


@pytest.mark.security
def test_the_database_refuses_to_shrink_move_back_or_reopen_an_allocation(plan_side, ledger):
    demand = open_demand(plan_side, ledger, quantity="10")
    item = allocate(plan_side, ledger, demand, "a", "6").allocation
    ledger.receive(plan_side.ctx, demand.demand_id, item.allocation_id, Decimal("2"))
    ledger.confirm(plan_side.ctx, demand.demand_id, item.allocation_id)
    admin = plan_side.env["admin"]
    for statement in (
        "UPDATE manager_demand_allocations SET quantity=2",
        "UPDATE manager_demand_allocations SET received=1",
        "UPDATE manager_demand_allocations SET state='potential'",
        "UPDATE manager_demand_allocations SET source_ref='바꿈'",
        "UPDATE manager_demand_allocations SET available_at=available_at+interval '1 day'",
        "UPDATE manager_demand_allocations SET released=5",
        "UPDATE manager_demand_allocations SET created_by_actor_id='다른 담당자'",
        "UPDATE manager_demand_allocations SET created_by_run_id=NULL",
    ):
        with pytest.raises(psycopg.errors.Error):
            admin.execute(statement)
    stored = rows(plan_side, "manager_demand_allocations")[0]
    assert (stored["quantity"], stored["received"], stored["released"], stored["state"]) == (
        Decimal("6"),
        Decimal("2"),
        Decimal("0"),
        "confirmed",
    )


@pytest.mark.security
def test_a_settled_allocation_does_not_change_again(plan_side, ledger):
    demand = open_demand(plan_side, ledger, quantity="10")
    item = allocate(plan_side, ledger, demand, "a", "3").allocation
    assert ledger.receive(plan_side.ctx, demand.demand_id, item.allocation_id, Decimal("3")).applied
    with pytest.raises(psycopg.errors.Error):
        plan_side.env["admin"].execute("UPDATE manager_demand_allocations SET state='confirmed'")


@pytest.mark.security
def test_demand_records_are_never_deleted_and_a_demand_never_changes(plan_side, ledger):
    demand = open_demand(plan_side, ledger)
    allocate(plan_side, ledger, demand, "a", "3")
    admin = plan_side.env["admin"]
    for statement in (
        "DELETE FROM manager_demand_allocations",
        "DELETE FROM manager_demands",
        "UPDATE manager_demands SET quantity=1",
        "UPDATE manager_demands SET allowed_surplus=99",
        "UPDATE manager_demands SET needed_until=needed_until+interval '1 day'",
    ):
        with pytest.raises(psycopg.errors.Error):
            admin.execute(statement)
    assert counts(plan_side) == {"manager_demands": 1, "manager_demand_allocations": 1}


@pytest.mark.security
def test_a_session_of_another_tenant_sees_and_writes_nothing(plan_side, ledger):
    demand = open_demand(plan_side, ledger)
    allocate(plan_side, ledger, demand, "a", "3")
    access = plan_side.sources.resolve_access(plan_side.ctx)
    stranger_tenant, stranger_actor = str(uuid4()), str(uuid4())
    with plan_side.env["app"]() as conn, conn.transaction():
        GucTenantScope(stranger_tenant, stranger_actor, "owner").apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            for table in LEDGER_TABLES:
                cur.execute(f"SELECT count(*) AS n FROM {table}")
                assert cur.fetchone()["n"] == 0, table
    with pytest.raises(psycopg.errors.Error):
        with plan_side.env["app"]() as conn, conn.transaction():
            GucTenantScope(stranger_tenant, stranger_actor, "owner").apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "INSERT INTO manager_demands(tenant_id,demand_id,store_id,kind,subject,source_ref,"
                    "needed_from,needed_until,quantity,allowed_surplus,opened_by_actor_id,"
                    "opened_by_run_id,created_at) "
                    "VALUES (%s,gen_random_uuid(),%s,'inventory','x','forged',now(),now(),1,0,%s,%s,now())",
                    (
                        access.tenant_id,
                        str(plan_side.ctx.identity.store_id),
                        stranger_actor,
                        plan_side.ctx.identity.run_id,
                    ),
                )
    assert counts(plan_side) == {"manager_demands": 1, "manager_demand_allocations": 1}


def test_a_call_without_its_server_bound_case_is_refused(plan_side, ledger):
    from dataclasses import replace

    identity = plan_side.ctx.identity
    stripped = replace(
        plan_side.ctx,
        identity=replace(
            identity,
            authority_context={
                k: v for k, v in identity.authority_context.items() if k != "manager_case_id"
            },
        ),
    )
    with pytest.raises(PermissionDenied, match="server-bound Case"):
        ledger.open_demand(
            stripped,
            kind=DemandKind.INVENTORY,
            subject="우유",
            source_ref="no-case",
            needed_from=now(),
            needed_until=now() + timedelta(days=1),
            quantity=Decimal("1"),
        )
    assert counts(plan_side)["manager_demands"] == 0


# ── 변이 점검에서 살아남았던 자리 ───────────────────────────────────────────────────────


@contextmanager
def owner_cursor(side):
    access = side.sources.resolve_access(side.ctx)
    with side.env["app"]() as conn, conn.transaction():
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            bind_operational_actor(
                cur, access, str(side.ctx.identity.store_id), side.sources._metadata
            )
            yield cur, access


def test_a_demand_and_a_claim_made_by_a_run_record_that_run(plan_side, ledger):
    demand = open_demand(plan_side, ledger)
    allocate(plan_side, ledger, demand, "a", "3")
    run_id = str(plan_side.ctx.identity.run_id)
    [stored_demand] = rows(plan_side, "manager_demands")
    [stored_claim] = rows(plan_side, "manager_demand_allocations")
    assert str(stored_demand["opened_by_run_id"]) == run_id
    assert str(stored_claim["created_by_run_id"]) == run_id
    assert stored_claim["created_by_actor_id"] == stored_demand["opened_by_actor_id"]


def test_a_demand_is_found_only_through_the_store_it_belongs_to(plan_side, ledger):
    demand = open_demand(plan_side, ledger)
    with owner_cursor(plan_side) as (cur, access):
        mine = LedgerWriter(
            access.tenant_id, str(plan_side.ctx.identity.store_id), access.actor_id, None
        )
        other = LedgerWriter(access.tenant_id, str(uuid4()), access.actor_id, None)
        assert DemandLedgerSql.read(cur, mine, demand.demand_id).demand_id == demand.demand_id
        assert DemandLedgerSql.read(cur, other, demand.demand_id) is None
        with pytest.raises(PermissionDenied, match="no such demand"):
            DemandLedgerSql.require(cur, other, demand.demand_id)


def test_a_losing_claim_gets_a_clean_refusal_even_when_both_calls_read_the_same_free_room(
    plan_side, ledger, monkeypatch
):
    """판단과 쓰기 사이에 틈을 벌려 둘이 같은 빈자리를 읽게 한다. 장부 잠금이 있으면 진 쪽은 새로 읽는다."""
    real = ledger_module.decide_allocation

    def slow(demand, request):
        decision = real(demand, request)
        time.sleep(0.8)
        return decision

    monkeypatch.setattr(ledger_module, "decide_allocation", slow)
    demand = open_demand(plan_side, ledger, quantity="10")
    barrier = threading.Barrier(2)

    def attempt(label):
        barrier.wait()
        return allocate(plan_side, ledger, demand, label, "6")

    with ThreadPoolExecutor(2) as pool:
        results = [
            f.result(timeout=90) for f in [pool.submit(attempt, "X"), pool.submit(attempt, "Y")]
        ]
    assert sorted(r.allocated for r in results) == [False, True]
    assert [r.refusal for r in results if not r.allocated] == [AllocationRefusal.OVER_ALLOCATED]
    assert occupied(plan_side, demand.demand_id) == Decimal("6")


def test_distinct_runs_competing_for_supply_return_a_clean_over_allocation_refusal(
    two_case_plan_side, monkeypatch
):
    side = two_case_plan_side
    ledger = PostgresDemandLedger(side.derived)
    demand = open_demand(side, ledger, quantity="10")
    real = ledger_module.decide_allocation
    other_decided = threading.Event()
    seen = []

    def hold_first_decision(current, request):
        decision = real(current, request)
        seen.append(len(current.allocations))
        if len(seen) == 1:
            other_decided.wait(timeout=1)
        else:
            other_decided.set()
        return decision

    monkeypatch.setattr(ledger_module, "decide_allocation", hold_first_decision)
    barrier = threading.Barrier(2)

    def attempt(index, context):
        barrier.wait(timeout=10)
        return ledger.allocate(
            context,
            demand.demand_id,
            source_ref=f"supplier-{index}",
            quantity=Decimal("6"),
            available_at=demand.needed_from + timedelta(hours=1),
        )

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(attempt, i, ctx) for i, ctx in enumerate((side.ctx, side.peer_ctx))]
        results = [future.result(timeout=90) for future in futures]
    assert seen == [0, 1]
    assert sorted(result.allocated for result in results) == [False, True]
    assert [result.refusal for result in results if not result.allocated] == [
        AllocationRefusal.OVER_ALLOCATED
    ]
    assert counts(side)["manager_demand_allocations"] == 1
    assert occupied(side, demand.demand_id) == Decimal("6")


@pytest.mark.security
def test_the_database_serializes_competing_supply_even_without_the_adapter(plan_side, ledger):
    side = plan_side
    demand = open_demand(side, ledger, quantity="10")
    ready = threading.Event()
    peer_pid = []

    def insert(cur, ref):
        cur.execute(
            "INSERT INTO manager_demand_allocations(tenant_id,demand_id,allocation_id,store_id,"
            "source_ref,quantity,available_at,state,created_by_actor_id,created_at,updated_at) "
            "SELECT tenant_id,demand_id,gen_random_uuid(),store_id,%s,6,needed_from,'potential',"
            "app.current_actor_id(),now(),now() FROM manager_demands WHERE demand_id=%s",
            (ref, demand.demand_id),
        )

    def second_insert():
        with owner_cursor(side) as (cur, _access):
            cur.execute("SELECT pg_backend_pid() AS pid")
            peer_pid.append(cur.fetchone()["pid"])
            ready.set()
            insert(cur, "second")

    waiting_on_demand = False
    with ThreadPoolExecutor(1) as pool:
        with owner_cursor(side) as (cur, _access):
            insert(cur, "first")
            future = pool.submit(second_insert)
            assert ready.wait(timeout=10)
            deadline = time.monotonic() + 5
            while not future.done() and time.monotonic() < deadline:
                row = (
                    side.env["admin"]
                    .execute(
                        "SELECT wait_event,cardinality(pg_blocking_pids(pid)) AS blockers "
                        "FROM pg_stat_activity WHERE pid=%s",
                        (peer_pid[0],),
                    )
                    .fetchone()
                )
                if row and row["wait_event"] == "advisory" and row["blockers"] > 0:
                    waiting_on_demand = True
                    break
                time.sleep(0.01)
        with pytest.raises(psycopg.errors.CheckViolation, match="occupy more"):
            future.result(timeout=10)
    assert waiting_on_demand
    assert counts(side)["manager_demand_allocations"] == 1
    assert occupied(side, demand.demand_id) == Decimal("6")


@pytest.mark.security
def test_the_database_counts_received_supply_as_still_occupying_the_demand(plan_side, ledger):
    demand = open_demand(plan_side, ledger, quantity="10")
    item = allocate(plan_side, ledger, demand, "a", "10").allocation
    received = ledger.receive(plan_side.ctx, demand.demand_id, item.allocation_id, Decimal("10"))
    assert received.applied
    before = counts(plan_side)
    with pytest.raises(psycopg.errors.CheckViolation, match="occupy more"):
        raw_insert(
            plan_side,
            demand.demand_id,
            ref="over-after-receipt",
            quantity=1,
            available_at=now() + timedelta(hours=1),
        )
    assert counts(plan_side) == before and occupied(plan_side, demand.demand_id) == Decimal("10")


@pytest.mark.security
def test_supply_at_the_exact_deadline_is_on_time_and_one_microsecond_later_is_not(
    plan_side, ledger
):
    demand = open_demand(plan_side, ledger, needed_until=now() + timedelta(hours=3))
    raw_insert(
        plan_side,
        demand.demand_id,
        ref="exactly-on-time",
        quantity=1,
        available_at=demand.needed_until,
    )
    with pytest.raises(psycopg.errors.CheckViolation, match="after the deadline"):
        raw_insert(
            plan_side,
            demand.demand_id,
            ref="one-tick-late",
            quantity=1,
            available_at=demand.needed_until + timedelta(microseconds=1),
        )
    assert occupied(plan_side, demand.demand_id) == Decimal("1")


@pytest.mark.security
def test_a_new_allocation_cannot_start_with_a_quantity_already_released(plan_side, ledger):
    demand = open_demand(plan_side, ledger, quantity="10")
    before = counts(plan_side)
    with pytest.raises(psycopg.errors.CheckViolation, match="untouched"):
        raw_insert(
            plan_side,
            demand.demand_id,
            ref="pre-released",
            quantity=2,
            available_at=now() + timedelta(hours=1),
            released=1,
        )
    assert counts(plan_side) == before


# ── 갱신 가드는 점주 세션에서 한 번에 하나씩 본다 ─────────────────────────────────────────
#
# 관리자 연결에는 테넌트 GUC가 없어서 갱신 트리거의 첫 줄(현재 세션 확인)이 항상 먼저 거절한다.
# 그래서 관리자 세션 시험은 '식별 정보 불변', '앞으로만 이동', '정산 뒤 불변'을 가르지 못한다.
# 아래 시험은 점주 세션에서, 다른 가드가 걸리지 않는 깨끗한 행 하나에 필드 하나만 바꾼다.


def clean_allocation(side, ledger, quantity="3"):
    demand = open_demand(side, ledger, quantity="10")
    return demand, allocate(side, ledger, demand, "a", quantity).allocation


def update_allocation(side, allocation_id, assignment):
    # assignment 는 시험이 정한 상수 조각이며 모델이나 요청 값이 아니다.
    with owner_cursor(side) as (cur, _access):
        cur.execute(
            f"UPDATE manager_demand_allocations SET {assignment} WHERE allocation_id=%s",
            (allocation_id,),
        )


@pytest.mark.security
@pytest.mark.parametrize(
    "assignment",
    [
        "quantity=quantity+1",
        "source_ref='바꿈'",
        "available_at=available_at+interval '1 hour'",
        "created_by_actor_id='다른 담당자'",
        "created_by_run_id=NULL",
    ],
)
def test_an_allocation_keeps_its_quantity_source_and_supply_time(plan_side, ledger, assignment):
    _demand, item = clean_allocation(plan_side, ledger)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="keeps its identity"):
        update_allocation(plan_side, item.allocation_id, assignment)
    [stored] = rows(plan_side, "manager_demand_allocations")
    assert stored["quantity"] == Decimal("3") and stored["source_ref"] == "a"


@pytest.mark.security
def test_a_received_quantity_never_goes_back(plan_side, ledger):
    demand, item = clean_allocation(plan_side, ledger)
    assert ledger.receive(plan_side.ctx, demand.demand_id, item.allocation_id, Decimal("1")).applied
    with pytest.raises(psycopg.errors.CheckViolation, match="only moves forward"):
        update_allocation(plan_side, item.allocation_id, "received=0")
    assert rows(plan_side, "manager_demand_allocations")[0]["received"] == Decimal("1")


@pytest.mark.security
def test_a_released_quantity_never_goes_back(plan_side, ledger):
    demand, item = clean_allocation(plan_side, ledger)
    assert ledger.release(plan_side.ctx, demand.demand_id, item.allocation_id, Decimal("1")).applied
    with pytest.raises(psycopg.errors.CheckViolation, match="only moves forward"):
        update_allocation(plan_side, item.allocation_id, "released=0")
    assert rows(plan_side, "manager_demand_allocations")[0]["released"] == Decimal("1")


@pytest.mark.security
def test_a_confirmed_allocation_is_not_reopened(plan_side, ledger):
    demand, item = clean_allocation(plan_side, ledger)
    assert ledger.confirm(plan_side.ctx, demand.demand_id, item.allocation_id).applied
    with pytest.raises(psycopg.errors.CheckViolation, match="only moves forward"):
        update_allocation(plan_side, item.allocation_id, "state='potential'")
    assert rows(plan_side, "manager_demand_allocations")[0]["state"] == "confirmed"


@pytest.mark.security
def test_a_settled_allocation_does_not_change_even_toward_confirmed(plan_side, ledger):
    demand, item = clean_allocation(plan_side, ledger)
    assert ledger.receive(plan_side.ctx, demand.demand_id, item.allocation_id, Decimal("3")).applied
    with pytest.raises(psycopg.errors.CheckViolation, match="settled one does not change"):
        update_allocation(plan_side, item.allocation_id, "state='confirmed'")


@pytest.mark.security
def test_received_and_released_together_never_exceed_the_quantity(plan_side, ledger):
    _demand, item = clean_allocation(plan_side, ledger)
    with pytest.raises(psycopg.errors.CheckViolation):
        update_allocation(plan_side, item.allocation_id, "received=4")
    assert rows(plan_side, "manager_demand_allocations")[0]["received"] == Decimal("0")


@pytest.mark.security
def test_a_demand_without_any_allocation_is_still_never_deleted(plan_side, ledger):
    open_demand(plan_side, ledger)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="never deleted"):
        plan_side.env["admin"].execute("DELETE FROM manager_demands")
    assert counts(plan_side)["manager_demands"] == 1


@pytest.mark.security
def test_an_allocation_cannot_point_at_the_demand_of_another_store(plan_side, ledger):
    demand = open_demand(plan_side, ledger)
    access = plan_side.sources.resolve_access(plan_side.ctx)
    other_store = str(uuid4())
    plan_side.env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'분점')",
        (other_store, access.tenant_id),
    )
    with pytest.raises(psycopg.errors.ForeignKeyViolation, match="demand of its own store"):
        with owner_cursor(plan_side) as (cur, _access):
            cur.execute(
                "INSERT INTO manager_demand_allocations(tenant_id,demand_id,allocation_id,store_id,"
                "source_ref,quantity,available_at,state,received,released,created_by_actor_id,"
                "created_by_run_id,created_at,updated_at) "
                "VALUES (%s,%s,gen_random_uuid(),%s,'cross-store',1,%s,'potential',0,0,%s,%s,now(),now())",
                (
                    access.tenant_id,
                    demand.demand_id,
                    other_store,
                    now() + timedelta(hours=1),
                    access.actor_id,
                    plan_side.ctx.identity.run_id,
                ),
            )
    assert counts(plan_side)["manager_demand_allocations"] == 0
