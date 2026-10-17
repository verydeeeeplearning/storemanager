"""Composition graph -> injected native tool -> PG assignment -> result and app output."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from src.domain.entities.manager_inventory import APPORTION_RECEIVED_STOCK_ACTION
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
from test.integration.test_manager_inventory_apportion_pg import seed_inventory
from test.integration.test_manager_morning_check_graph_pg import tick_the_check
from test.integration.test_manager_morning_check_pg import EXTERNAL_TABLES, external_effects

pytestmark = pytest.mark.integration


def test_the_actual_operational_graph_apportions_and_reports_existing_stock_once(production):
    services = derived_services(production)
    services = replace(services, inventory=PostgresManagerInventory(services.derived_tasks))
    value = production[-1]
    item = seed_inventory(
        SimpleNamespace(
            env=value,
            store=value["conversation"].store_ids[0],
            tasks=services.derived_tasks,
            sources=services.operational_sources,
        )
    )
    write_policy(value, "F07", allowed=("accept_inventory_work", APPORTION_RECEIVED_STOCK_ACTION))
    _, parent = tick_the_check(production, services)
    parent_gateway, _ = gateway_for(
        parent,
        parent_script(
            [
                open_call(
                    feature_id="F07",
                    work_summary="기록된 여유 입고를 필요한 수요에 배정합니다.",
                    completion_conditions=[],
                    inventory_demand_id=item.request.demand_id,
                )
            ]
        ),
    )
    assert drive(parent, parent_gateway).done
    child = claim_child(production, parent)
    args = {
        "demand_id": item.request.demand_id,
        "source_receipt_id": item.request.source_receipt_id,
        "quantity": "7",
    }
    gateway, calls = gateway_for(
        child,
        [
            ("", (ModelToolCall("manager_inventory_context", {"sku": "beans"}, "read-stock"),)),
            (
                "",
                (
                    ModelToolCall(
                        "manager_inventory_context",
                        {
                            "view": "demands",
                            "sku": "beans",
                        },
                        "read-needs",
                    ),
                ),
            ),
            (
                "",
                (
                    ModelToolCall(
                        "manager_inventory_context",
                        {
                            "demand_id": item.request.demand_id,
                        },
                        "read-inventory",
                    ),
                ),
            ),
            ("", (ModelToolCall("manager_apportion_received_stock", args, "assign-inventory"),)),
            (
                "",
                (
                    ModelToolCall(
                        "manager_inventory_context",
                        {
                            "view": "demands",
                            "demand_id": item.request.demand_id,
                        },
                        "verify-assignment",
                    ),
                ),
            ),
            (
                "",
                (
                    ModelToolCall(
                        "record_result", {"summary": "입고 7kg을 배정했습니다."}, "result"
                    ),
                ),
            ),
            (
                "",
                (
                    ModelToolCall(
                        "manager_answer",
                        {
                            "text": "필요한 입고량 7kg을 채웠습니다. "
                            "품절·폐기 효과는 확인 전입니다.",
                        },
                        "answer",
                    ),
                ),
            ),
            ("", (ModelToolCall("complete_case", {}, "complete-inventory"),)),
            ("기록된 입고를 배정했습니다.", ()),
        ],
    )
    outcome = drive(child, gateway)
    assert outcome.done and outcome.termination_reason == "completed" and len(calls) == 8
    assert "manager_apportion_received_stock" in str(calls[0])
    admin = value["admin"]
    [row] = admin.execute("SELECT * FROM inventory_supply_apportionments").fetchall()
    assert str(row["created_by_run_id"]) == child[1].run_id
    assert row["tool_call_ref"] == "assign-inventory"
    assert (
        admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE case_id=%s", (row["case_id"],)
        ).fetchone()["lifecycle"]
        == "resolved"
    )
    assert admin.execute("SELECT sum(quantity) n FROM inventory_movements").fetchone()["n"] == 7
    assert (
        admin.execute(
            "SELECT count(*) n FROM agent_manager_operational_outputs WHERE run_id=%s",
            (child[1].run_id,),
        ).fetchone()["n"]
        == 1
    )
    assert external_effects(value) == dict.fromkeys(EXTERNAL_TABLES, 0)
    assert (
        admin.execute(
            "SELECT count(*) n FROM agent_manager_action_choices WHERE run_id=%s AND handed_over",
            (child[1].run_id,),
        ).fetchone()["n"]
        == 0
    )
