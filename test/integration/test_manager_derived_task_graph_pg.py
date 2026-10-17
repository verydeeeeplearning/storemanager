# ruff: noqa: E501
"""Morning check -> derived task tool -> child run -> actual LangGraph driver (PLAN71 R2, RM-02).

Real pieces: the owner's own morning setting and delegation, the tick's due pass, the run queue
claim, the operational current guards, the tool and output triggers, the derived task witness and
the actual agent graph for both the opening run and the child run. The model is a fixed
transcript, so this is wiring evidence, not model quality. A derived task never leaves a human
acceptance record and never any external effect.
"""

from dataclasses import replace

import pytest
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ModelToolCall
from src.domain.services.standing_acceptance import ACCEPT_ACTION_BY_FEATURE
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks
from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import drive, gateway_for
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_derived_task_pg import write_policy
from test.integration.test_manager_morning_check_graph_pg import morning_services, tick_the_check
from test.integration.test_manager_morning_check_pg import EXTERNAL_TABLES, external_effects

pytestmark = pytest.mark.integration

MARGIN = ACCEPT_ACTION_BY_FEATURE["F05"]
TASK_SUMMARY = "원두 마진이 낮은 메뉴를 점검합니다."
CONDITION = "마진이 낮은 메뉴의 원가 근거를 확인한다"
PARENT_RESULT = "오늘 점검 중 마진 점검이 필요한 메뉴를 발견해 업무를 열었습니다."
CHILD_RESULT = "마진 점검 업무를 확인했고 원가 근거가 부족한 메뉴를 기록했습니다."


def derived_services(production):
    services = morning_services(production)
    tasks = PostgresManagerDerivedTasks(
        services.operational_sources,
        services.wakeups._runs,
        retention_policy_ref="retention:derived-task-graph",
        retention_seconds=14 * 86400,
        salt_version="derived-v1",
        delegation=PostgresStandingDelegation(),
    )
    return replace(services, derived_tasks=tasks)


def open_call(call_id="open-task", **changes):
    arguments = {
        "feature_id": "F05",
        "work_summary": TASK_SUMMARY,
        "completion_conditions": [CONDITION],
        **changes,
    }
    return ModelToolCall("manager_open_task", arguments, call_id)


def parent_script(open_calls):
    return [
        ("", tuple(open_calls)),
        ("", (ModelToolCall("record_result", {"summary": PARENT_RESULT}, "parent-record"),)),
        ("", (ModelToolCall("manager_answer", {"text": PARENT_RESULT}, "parent-answer"),)),
        (PARENT_RESULT, ()),
    ]


def claim_child(production, check_run):
    """Claim the run the tool opened, exactly as the queue would, and resolve its context."""
    services, _, _, resolver, tracer, _, value = check_run
    admin = value["admin"]
    [wake] = admin.execute(
        "SELECT run_id,acting_for_actor_id,acting_for_role FROM agent_manager_wakeups "
        "WHERE kind='derived_task'"
    ).fetchall()
    scope = GucTenantScope(
        value["access"].tenant_id, str(wake["acting_for_actor_id"]), wake["acting_for_role"]
    )
    [claimed] = PostgresRunQueue(value["app"], lease_seconds=900).claim_due("derived-graph", scope)
    assert str(claimed.run_id) == str(wake["run_id"])
    context = resolver.resolve(
        claimed.run_id, scope, lease_owner=claimed.lease_owner, run_version=claimed.run_version
    )
    assert context.identity.authority_context["manager_wakeup_kind"] == "derived_task"
    return (services, claimed, scope, resolver, tracer, context, value)


def test_the_opening_run_creates_the_task_and_the_child_run_records_its_own_result(production):
    services = derived_services(production)
    value = production[-1]
    admin = value["admin"]
    write_policy(value, "F05", allowed=(MARGIN,))
    _, parent = tick_the_check(production, services)
    gateway, calls = gateway_for(parent, parent_script([open_call()]))
    done = drive(parent, gateway)
    assert done.done and done.termination_reason == "completed" and len(calls) == 4

    [task] = admin.execute("SELECT * FROM agent_manager_derived_tasks").fetchall()
    assert (task["feature_id"], task["delegation_action"], task["ordinal"]) == ("F05", MARGIN, 1)
    assert task["work_summary"] == TASK_SUMMARY and task["completion_conditions"] == [CONDITION]
    assert str(task["parent_run_id"]) == str(parent[1].run_id)
    [child_case] = admin.execute(
        "SELECT * FROM manager_cases WHERE source_type='manager_derived_task'"
    ).fetchall()
    assert str(child_case["case_id"]) == str(task["child_case_id"])
    assert child_case["effect_capability"] == "READ_ONLY" and child_case["owner_kind"] == "agent"
    for table in ("agent_accepted_intent_snapshots", "agent_intent_commands"):
        assert admin.execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0, table

    child_run = claim_child(production, parent)
    gateway, calls = gateway_for(
        child_run,
        [
            ("", (ModelToolCall("manager_margin_evidence", {}, "task-read"),)),
            ("", (ModelToolCall("record_result", {"summary": CHILD_RESULT}, "task-record"),)),
            ("", (ModelToolCall("manager_answer", {"text": CHILD_RESULT}, "task-answer"),)),
            (CHILD_RESULT, ()),
        ],
    )
    finished = drive(child_run, gateway)
    assert finished.done and finished.termination_reason == "completed" and len(calls) == 4
    system = "\n".join(
        str(m.get("content", ""))
        for m in gateway.requests[0].raw_payload["messages"]
        if m.get("role") == "system"
    )
    assert '"input_kind": "derived_task"' in system and TASK_SUMMARY in system
    assert str(task["child_case_id"]) in system and CONDITION in system

    [receipt] = admin.execute(
        "SELECT action,terminal,case_id FROM agent_manager_case_tool_receipts WHERE run_id=%s",
        (child_run[1].run_id,),
    ).fetchall()
    assert receipt["action"] == "record_result" and str(receipt["case_id"]) == str(
        task["child_case_id"]
    )
    outputs = admin.execute(
        "SELECT count(*) n FROM agent_manager_operational_outputs WHERE run_id=%s",
        (child_run[1].run_id,),
    ).fetchone()["n"]
    assert outputs == 1
    assert external_effects(value) == dict.fromkeys(EXTERNAL_TABLES, 0)


def test_the_parent_is_offered_the_tool_and_the_child_is_not(production):
    services = derived_services(production)
    value = production[-1]
    write_policy(value, "F05", allowed=(MARGIN,))
    _, parent = tick_the_check(production, services)
    parent_gateway, parent_calls = gateway_for(parent, parent_script([open_call()]))
    drive(parent, parent_gateway)
    assert "manager_open_task" in str(parent_calls[0])

    child_run = claim_child(production, parent)
    child_gateway, child_calls = gateway_for(
        child_run,
        [
            ("", (ModelToolCall("record_result", {"summary": CHILD_RESULT}, "task-record"),)),
            ("", (ModelToolCall("manager_answer", {"text": CHILD_RESULT}, "task-answer"),)),
            (CHILD_RESULT, ()),
        ],
    )
    drive(child_run, child_gateway)
    assert "manager_open_task" not in str(child_calls[0])


def test_an_undelegated_kind_returns_a_structured_refusal_and_opens_nothing(production):
    services = derived_services(production)
    value = production[-1]
    admin = value["admin"]
    _, parent = tick_the_check(production, services)
    gateway, calls = gateway_for(parent, parent_script([open_call()]))
    done = drive(parent, gateway)
    assert done.done and len(calls) == 4
    tool_results = [
        str(m.get("content", ""))
        for m in gateway.requests[1].raw_payload["messages"]
        if m.get("role") == "tool"
    ]
    assert any("not_opened" in text and "not_delegated" in text for text in tool_results)
    for table in ("agent_manager_derived_tasks", "agent_accepted_intent_snapshots"):
        assert admin.execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0, table
    assert (
        admin.execute(
            "SELECT count(*) n FROM manager_cases WHERE source_type='manager_derived_task'"
        ).fetchone()["n"]
        == 0
    )


def test_withdrawing_the_delegation_after_the_task_opened_rejects_the_child_runs_tools(production):
    services = derived_services(production)
    value = production[-1]
    write_policy(value, "F05", allowed=(MARGIN,))
    _, parent = tick_the_check(production, services)
    gateway, _ = gateway_for(parent, parent_script([open_call()]))
    drive(parent, gateway)
    child_run = claim_child(production, parent)
    context = child_run[5]
    [task] = (
        value["admin"].execute("SELECT child_case_id FROM agent_manager_derived_tasks").fetchall()
    )
    write_policy(value, "F05", version=2, allowed=(), forbidden=(MARGIN,))
    with pytest.raises(PermissionDenied):
        services.operational_sources.assert_current(context)
    with pytest.raises(PermissionDenied):
        services.followups.record_result(context, str(task["child_case_id"]), CHILD_RESULT, "late")
