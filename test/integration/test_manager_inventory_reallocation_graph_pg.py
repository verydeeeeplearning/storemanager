"""The composed graph moves a late pending balance and waits with its receipt goal open."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.persistence.manager_inventory import PostgresManagerInventory

from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import (
    drive,
    gateway_for,
)
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_derived_task_graph_pg import (
    claim_child,
    derived_services,
    open_call,
    parent_script,
)
from test.integration.test_manager_derived_task_pg import write_policy
from test.integration.test_manager_inventory_reallocation_pg import ACTION, seed_pending
from test.integration.test_manager_morning_check_graph_pg import tick_the_check
from test.integration.test_manager_morning_check_pg import EXTERNAL_TABLES, external_effects

pytestmark = pytest.mark.integration


def test_operational_graph_reallocates_once_and_schedules_an_unfulfilled_need(production):
    run_pending_graph(production)


def test_operational_graph_splits_with_current_authority_and_nullable_remaining_quantity(
    production,
):
    run_pending_graph(production, split=True)


def run_pending_graph(production, *, wait_seconds=3600, split=False):
    services = derived_services(production)
    services = replace(services, inventory=PostgresManagerInventory(services.derived_tasks))
    value = production[-1]
    item = seed_pending(
        SimpleNamespace(
            env=value,
            store=value["conversation"].store_ids[0],
            tasks=services.derived_tasks,
            sources=services.operational_sources,
        )
    )
    write_policy(value, "F07", allowed=("accept_inventory_work", ACTION))
    _, parent = tick_the_check(production, services)
    parent_gateway, _ = gateway_for(
        parent,
        parent_script(
            [
                open_call(
                    feature_id="F07",
                    work_summary="늦은 주문 잔량 배분과 원래 수요의 입고 확인",
                    completion_conditions=[],
                    inventory_demand_id=item.request.demand_id,
                ),
            ]
        ),
    )
    assert drive(parent, parent_gateway).done
    child = claim_child(production, parent)
    due = (datetime.now(UTC) + timedelta(seconds=wait_seconds)).isoformat()
    steps = [
        ("manager_inventory_context", {"demand_id": item.request.demand_id}, "read-original"),
        ("manager_inventory_context", {"demand_id": item.move.target_demand_id}, "read-future"),
        (
            "manager_reallocate_pending_stock",
            {
                "source_allocation_id": item.original,
                "target_demand_id": item.move.target_demand_id,
                "expected_pending_quantity": "5",
                **({"transfer_quantity": "3"} if split else {}),
            },
            "move-pending",
        ),
        ("manager_inventory_context", {"demand_id": item.request.demand_id}, "verify-original"),
        (
            "record_result",
            {"summary": "미입고 5kg을 뒤 기간 수요로 옮겼고 원래 수요는 5kg 부족합니다."},
            "record-move",
        ),
        ("schedule_check", {"due_at": due}, "wait-for-source"),
        (
            "manager_answer",
            {
                "text": "미입고 5kg을 뒤 기간에 배분했습니다. 원래 입고는 2kg이며 "
                "5kg 부족해 예약한 시각에 다시 확인합니다."
            },
            "answer-move",
        ),
    ]
    if split:
        steps[3:3] = [
            ("manager_inventory_context", {"demand_id": item.request.demand_id}, "read-remainder"),
            (
                "manager_reallocate_pending_stock",
                {
                    "source_allocation_id": item.original,
                    "target_demand_id": item.move.target_demand_id,
                    "expected_pending_quantity": "2",
                    "transfer_quantity": None,
                },
                "move-remainder",
            ),
        ]
    gateway, calls = gateway_for(
        child,
        [
            *(("", (ModelToolCall(name, args, call_id),)) for name, args, call_id in steps),
            ("입고 부족분을 계속 확인합니다.", ()),
        ],
    )
    outcome = drive(child, gateway)
    assert outcome.done
    assert "manager_reallocate_pending_stock" in str(calls[0])
    admin = value["admin"]
    moves = admin.execute("SELECT * FROM inventory_pending_reallocations").fetchall()
    assert len(moves) == (2 if split else 1)
    assert sorted(row["canonical_quantity"] for row in moves) == ([2, 3] if split else [5])
    move = moves[0]
    assert str(move["created_by_run_id"]) == child[1].run_id
    case = admin.execute(
        "SELECT lifecycle,next_check_at FROM manager_cases WHERE case_id=%s", (move["case_id"],)
    ).fetchone()
    assert case["lifecycle"] == "monitoring" and case["next_check_at"] is not None
    original = admin.execute(
        "SELECT received,released FROM manager_demand_allocations WHERE allocation_id=%s",
        (item.original,),
    ).fetchone()
    assert original["received"] == 2 and original["released"] == 5
    assert admin.execute("SELECT sum(quantity) n FROM inventory_movements").fetchone()["n"] == 2
    assert (
        admin.execute(
            "SELECT count(*) n FROM agent_manager_operational_outputs WHERE run_id=%s",
            (child[1].run_id,),
        ).fetchone()["n"]
        == 1
    )
    assert external_effects(value) == dict.fromkeys(EXTERNAL_TABLES, 0)
    return SimpleNamespace(item=item, child=child, services=services, outcome=outcome)
