"""Native retarget keeps the physical root and the current source objective bound."""

import json
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from src.application.use_cases.manager_agent_followups import ManagerAgentFollowups
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_inventory import InventoryReallocationRequest
from src.domain.errors import FollowupLoopStopped, FollowupScheduleRejected, IllegalTransition
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.tools.manager_case_followups import build_manager_case_tools
from src.infrastructure.api.internal_operations import (
    InventoryDeliveryPromiseBody,
    InventoryDemandBody,
    InventoryPendingReallocationBody,
)
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)
from src.infrastructure.persistence.wakeup_claim_repository import db_now

from test.integration.test_manager_inventory_reallocation_pg import (
    ACTION,
    followups_for,
    operational,
)
from test.integration.test_manager_inventory_reallocation_pg import env as env
from test.integration.test_manager_inventory_reallocation_pg import parent as parent
from test.integration.test_manager_inventory_reallocation_pg import pending as pending
from test.integration.test_manager_inventory_reallocation_pg import wakeups as wakeups
from test.support.models import ScriptedChatModel, final_message, tool_call_message

pytestmark = pytest.mark.integration


def assigned_late(item):
    first = item.move.target_demand_id
    moved = item.product.reallocate_inventory_pending(
        item.owner,
        allocation_id=item.original,
        body=InventoryPendingReallocationBody(
            targetDemandId=UUID(first),
            expectedPendingQuantity=Decimal(5),
            unit="kg",
            sourceRef="synthetic:native-first-share",
            idempotencyKey="native:first-share",
        ),
    )
    child = moved["item"]["allocation_id"]
    first_demand = next(
        d
        for d in item.product.list_inventory_demands(item.owner, store_id=item.store)["items"]
        if d["demand_id"] == first
    )
    eta = first_demand["needed_until"] + timedelta(days=1)
    with item.env["admin"].cursor() as cur:
        observed = db_now(cur)
    item.product.record_inventory_delivery_promise(
        item.owner,
        allocation_id=item.original,
        body=InventoryDeliveryPromiseBody(
            expectedArrival=eta,
            occurredAt=observed,
            sourceRef="synthetic:native-further-delay",
            idempotencyKey="native:further-delay",
        ),
    )
    target = item.product.create_inventory_demand(
        item.owner,
        body=InventoryDemandBody(
            storeId=UUID(item.store),
            sku="beans",
            unit="kg",
            quantity=Decimal(5),
            neededFrom=eta - timedelta(hours=1),
            neededUntil=eta + timedelta(hours=6),
            sourceRef="synthetic:native-retarget-target",
        ),
    )["demand_id"]
    return first, child, target


@pytest.mark.parametrize("objective", ["physical_root", "assigned_source"])
def test_native_retarget_accepts_only_its_current_related_source_objective(pending, objective):
    item = pending
    first, child, target = assigned_late(item)
    if objective == "assigned_source":
        item.request = replace(item.request, demand_id=first)
    ctx = operational(item, allowed=(ACTION,))
    request = InventoryReallocationRequest(
        source_allocation_id=child,
        target_demand_id=target,
        expected_pending_quantity=Decimal(5),
        transfer_quantity=Decimal(2),
    )
    result = item.service.reallocate(ctx, request, "native:retarget")
    assert result["outcome"] == "reallocated", result
    assert result["previous_allocation_id"] == child
    assert result["requested_source_allocation_id"] == child
    assert result["source_allocation_id"] == item.original
    assert (
        result["source_allocation_pending_before"],
        result["source_allocation_pending_after"],
    ) == ("5", "3")
    assert result["source_received_quantity"] == "0"
    assert result["source_fulfilled"] is False and result["business_outcome_verified"] is False
    assert item.service.reallocate(ctx, request, "native:retarget") == result
    row = (
        item.env["admin"]
        .execute(
            "SELECT * FROM inventory_pending_reallocations WHERE previous_allocation_id=%s",
            (child,),
        )
        .fetchone()
    )
    assert row["created_by_run_id"] == UUID(ctx.identity.run_id)
    assert row["authority_basis"] == "standing_delegation" and row["delegation_policy_refs"]
    root = (
        item.env["admin"]
        .execute(
            "SELECT received,released FROM manager_demand_allocations WHERE allocation_id=%s",
            (item.original,),
        )
        .fetchone()
    )
    assert (root["received"], root["released"]) == (2, 5)

    case_id = ctx.identity.authority_context["manager_case_id"]
    followups = followups_for(item)
    recorded = followups.record_result(
        ctx, case_id, "추가 지연된 배분 중 미입고 2kg을 다시 옮겼습니다.", "retarget-result"
    )
    assert recorded.lifecycle.value == "executing"
    with pytest.raises(IllegalTransition, match="inventory_target_received"):
        followups.complete_case(ctx, case_id, "retarget-premature-complete")
    with item.env["admin"].cursor() as cur:
        due_at = db_now(cur) + timedelta(minutes=10)
    scheduled = followups.schedule_check(ctx, case_id, due_at, "retarget-wait")
    assert scheduled.subject_id == case_id
    output = PostgresManagerAgentOperationalOutput(item.env["app"], sources=item.sources)
    published = output.publish_final(
        ctx,
        "미입고 2kg을 다시 배분했습니다. 실제 입고가 부족해 10분 뒤 확인합니다.",
        "retarget-answer",
    )
    assert output.finished_waiting_output(ctx) == published

    task = (
        item.env["admin"]
        .execute(
            "SELECT inventory_demand_id,inventory_target_quantity,inventory_received_at_open "
            "FROM agent_manager_derived_tasks WHERE child_case_id=%s",
            (case_id,),
        )
        .fetchone()
    )
    assert str(task["inventory_demand_id"]) == item.request.demand_id
    assert task["inventory_target_quantity"] == 7
    assert task["inventory_received_at_open"] == (0 if objective == "assigned_source" else 2)


def test_valid_time_before_result_is_retryable_without_a_second_inventory_move(pending):
    item = pending
    first, child, target = assigned_late(item)
    item.request = replace(item.request, demand_id=first)
    ctx = operational(item, allowed=(ACTION,))
    assert (
        item.service.reallocate(
            ctx, InventoryReallocationRequest(child, target, Decimal(5)), "prerequisite-move"
        )["outcome"]
        == "reallocated"
    )

    def assert_current(context):
        item.sources.load_input(context)

    service = ManagerAgentFollowups(followups_for(item), assert_current=assert_current)
    tools = build_manager_case_tools(service, context=ctx)
    with item.env["admin"].cursor() as cur:
        due = db_now(cur) + timedelta(minutes=10)
    model = ScriptedChatModel(
        responses=[
            tool_call_message("schedule_check", {"due_at": due.isoformat()}, "before-result"),
            tool_call_message(
                "record_result", {"summary": "미입고 5kg을 다시 배분했습니다."}, "stored-result"
            ),
            tool_call_message("schedule_check", {"due_at": due.isoformat()}, "after-result"),
            final_message("저장된 다음 확인을 알립니다."),
        ],
        calls=[],
    )
    answer = create_agent(model=model, tools=list(tools), context_schema=StoreOsContext).invoke(
        {"messages": [{"role": "user", "content": "재배분 결과 기록 뒤 확인을 예약해"}]},
        context=StoreOsContext(StoreId(item.store)),
    )
    rejected = next(
        m for m in answer["messages"] if getattr(m, "tool_call_id", None) == "before-result"
    )
    assert json.loads(rejected.content)["reason"] == "current_result_required"
    case_id = ctx.identity.authority_context["manager_case_id"]
    receipts = (
        item.env["admin"]
        .execute(
            "SELECT action FROM agent_manager_case_tool_receipts "
            "WHERE case_id=%s ORDER BY created_at",
            (case_id,),
        )
        .fetchall()
    )
    assert [r["action"] for r in receipts] == ["record_result", "schedule_check"]
    assert (
        item.env["admin"]
        .execute(
            "SELECT count(*) n FROM inventory_pending_reallocations "
            "WHERE previous_allocation_id=%s",
            (child,),
        )
        .fetchone()["n"]
        == 1
    )
    task = (
        item.env["admin"]
        .execute(
            "SELECT inventory_demand_id,inventory_target_quantity,inventory_received_at_open "
            "FROM agent_manager_derived_tasks WHERE child_case_id=%s",
            (case_id,),
        )
        .fetchone()
    )
    assert str(task["inventory_demand_id"]) == item.request.demand_id
    assert task["inventory_target_quantity"] == 7
    assert task["inventory_received_at_open"] == 0


def test_a_check_before_any_inventory_move_is_not_told_to_record_a_missing_result(pending):
    item = pending
    ctx = operational(item, allowed=(ACTION,))
    case_id = ctx.identity.authority_context["manager_case_id"]
    with item.env["admin"].cursor() as cur:
        due_at = db_now(cur) + timedelta(minutes=10)
    with pytest.raises(IllegalTransition) as raised:
        followups_for(item).schedule_check(ctx, case_id, due_at, "before-any-move")
    assert not isinstance(raised.value, FollowupScheduleRejected)


def test_a_second_check_in_the_same_run_is_not_asked_for_a_result_it_already_has(pending):
    item = pending
    first, child, target = assigned_late(item)
    item.request = replace(item.request, demand_id=first)
    ctx = operational(item, allowed=(ACTION,))
    moved = item.service.reallocate(
        ctx, InventoryReallocationRequest(child, target, Decimal(5)), "second-check-move"
    )
    assert moved["outcome"] == "reallocated"
    case_id = ctx.identity.authority_context["manager_case_id"]
    followups = followups_for(item)
    followups.record_result(ctx, case_id, "미입고 5kg을 다시 배분했습니다.", "second-check-result")
    with item.env["admin"].cursor() as cur:
        first_due = db_now(cur) + timedelta(minutes=10)
    followups.schedule_check(ctx, case_id, first_due, "second-check-first")
    try:
        followups.schedule_check(
            ctx, case_id, first_due + timedelta(minutes=10), "second-check-again"
        )
    except FollowupLoopStopped:
        pass


def test_an_unrelated_goal_cannot_claim_the_assigned_share(pending):
    item = pending
    _, child, target = assigned_late(item)
    item.request = replace(item.request, demand_id=target)
    ctx = operational(item, allowed=(ACTION,))
    request = InventoryReallocationRequest(
        source_allocation_id=child,
        target_demand_id=target,
        expected_pending_quantity=Decimal(5),
        transfer_quantity=Decimal(2),
    )
    assert (
        item.service.reallocate(ctx, request, "wrong-objective")["reason"]
        == "outside_inventory_objective"
    )
    assert (
        item.env["admin"]
        .execute(
            "SELECT count(*) n FROM inventory_pending_reallocations "
            "WHERE previous_allocation_id=%s",
            (child,),
        )
        .fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("invalid_time", ["retention", "too_soon"])
def test_a_rejected_followup_time_can_be_corrected_after_the_retarget_and_result(
    pending, invalid_time
):
    item = pending
    first, child, target = assigned_late(item)
    item.request = replace(item.request, demand_id=first)
    ctx = operational(item, allowed=(ACTION,))
    result = item.service.reallocate(
        ctx, InventoryReallocationRequest(child, target, Decimal(5)), "recovery-move"
    )
    assert result["outcome"] == "reallocated"
    repository = followups_for(item)

    def assert_current(context):
        item.sources.load_input(context)

    service = ManagerAgentFollowups(repository, assert_current=assert_current)
    tools = build_manager_case_tools(service, context=ctx)
    with item.env["admin"].cursor() as cur:
        now = db_now(cur)
    correct_due = now + timedelta(minutes=10)
    case_id = ctx.identity.authority_context["manager_case_id"]
    expires_at = (
        item.env["admin"]
        .execute(
            "SELECT expires_at FROM agent_manager_derived_tasks WHERE child_case_id=%s", (case_id,)
        )
        .fetchone()["expires_at"]
    )
    bad_due = (
        expires_at + timedelta(days=1)
        if invalid_time == "retention"
        else now + timedelta(seconds=120)
    )
    model = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "recovery-result",
                        "name": "record_result",
                        "args": {"summary": "미입고 5kg을 옮겼고 실제 입고 부족은 남았습니다."},
                    },
                    {
                        "id": "recovery-bad-date",
                        "name": "schedule_check",
                        "args": {"due_at": bad_due.isoformat()},
                    },
                ],
            ),
            tool_call_message(
                "schedule_check", {"due_at": correct_due.isoformat()}, "recovery-date"
            ),
            final_message("저장된 10분 뒤 확인 예약을 알립니다."),
        ],
        calls=[],
    )
    answer = create_agent(model=model, tools=list(tools), context_schema=StoreOsContext).invoke(
        {"messages": [{"role": "user", "content": "재배분 뒤 10분 뒤 다시 확인해"}]},
        context=StoreOsContext(StoreId(item.store)),
    )
    rejected = next(
        m for m in answer["messages"] if getattr(m, "tool_call_id", None) == "recovery-bad-date"
    )
    hint = json.loads(rejected.content)
    assert hint.get("status") == "refused", hint
    assert hint["schedule_saved"] is False and hint["can_reschedule"] is True
    assert hint["reason"] == (
        "outside_operational_retention"
        if invalid_time == "retention"
        else "outside_operational_window"
    )
    assert correct_due < datetime.fromisoformat(hint["retention_expires_at"])
    case_id = ctx.identity.authority_context["manager_case_id"]
    receipts = (
        item.env["admin"]
        .execute(
            "SELECT action FROM agent_manager_case_tool_receipts "
            "WHERE case_id=%s ORDER BY created_at",
            (case_id,),
        )
        .fetchall()
    )
    assert [r["action"] for r in receipts] == ["record_result", "schedule_check"]
    assert (
        item.env["admin"]
        .execute(
            "SELECT count(*) n FROM inventory_pending_reallocations "
            "WHERE previous_allocation_id=%s",
            (child,),
        )
        .fetchone()["n"]
        == 1
    )
    active = (
        item.env["admin"]
        .execute(
            "SELECT due_at FROM agent_wakeup_commitments WHERE subject_id=%s AND status='active'",
            (case_id,),
        )
        .fetchall()
    )
    assert [r["due_at"] for r in active] == [correct_due]
    rendered = json.loads(item.sources.load_input(ctx))
    assert rendered["followup_constraints"]["minimum_delay_seconds"] == 300
    assert rendered["followup_constraints"]["retention_expires_at"] == hint["retention_expires_at"]
    output = PostgresManagerAgentOperationalOutput(item.env["app"], sources=item.sources)
    published = output.publish_final(ctx, "배분했고 10분 뒤 다시 확인합니다.", "recovery-answer")
    assert output.finished_waiting_output(ctx) == published
