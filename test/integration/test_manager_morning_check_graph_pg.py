"""Default morning check -> the composition's own tick pass -> actual LangGraph driver.

Real pieces: the owner's own setting (D2-10: nothing is adopted by the tick), the tick's due
pass (`build_native_due_pass`: the day's witness, child Case, service run), the run queue
claim, the operational current guards, the tool and output
triggers and the actual agent graph. The model is a fixed transcript, so this is wiring evidence,
not model quality. A check may record an in-app result; an owner question also publishes one
actual recipient-bound in-app notice. No external outbox, approval or staff contact is created.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep

import pytest
from src.domain.entities.manager_morning_check import MORNING_POLICY_REF
from src.domain.errors import IllegalTransition, PermissionDenied
from src.domain.interfaces.ports import ModelToolCall
from src.domain.services.korea_time import kst_date
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.composition.manager_agent import build_native_due_pass
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.manager_morning_days import PostgresManagerMorningDays
from src.infrastructure.persistence.manager_morning_settings import (
    PostgresManagerMorningSettings,
)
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
from test.integration.test_manager_morning_check_pg import (
    EXTERNAL_TABLES,
    external_effects,
    save,
    turn_on,
)
from test.integration.test_manager_native_round_graph_pg import native_services

pytestmark = pytest.mark.integration

RESULT_BODY = "오늘 아침 점검 결과입니다. 지원사업 준비 상태는 확인되지 않았습니다."
QUESTION = "오늘 점검에서 어떤 자료를 먼저 확인할까요?"


def morning_services(production):
    services = native_services(production)
    value = production[-1]
    value["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (value["other"].actor_id,),
    )
    app = value["app"]
    # The owner turned the check on with their own time and limit; today is open for it.
    turn_on(value, PostgresManagerMorningSettings(app), value["conversation"].store_ids[0])
    days = PostgresManagerMorningDays(
        services.operational_sources,
        services.wakeups._runs,
        retention_policy_ref="retention:morning-check-graph",
        retention_seconds=14 * 86400,
    )
    return replace(services, morning_days=days)


def tick_the_check(production, services):
    value = production[-1]
    tenant = value["access"].tenant_id
    due_pass = build_native_due_pass(services, worker_id="tick-worker", salt_version="morning-v1")
    deadline, report = monotonic() + 20, None
    while monotonic() < deadline:
        report = due_pass(tenant)
        if report.runs:
            break
        sleep(0.2)
    assert report is not None and report.runs == 1, report
    [wake] = (
        value["admin"]
        .execute(
            "SELECT run_id,acting_for_actor_id,acting_for_role FROM agent_manager_wakeups "
            "WHERE kind='morning_check'"
        )
        .fetchall()
    )
    scope = GucTenantScope(tenant, str(wake["acting_for_actor_id"]), wake["acting_for_role"])
    [claimed] = PostgresRunQueue(value["app"], lease_seconds=900).claim_due("morning-graph", scope)
    assert str(claimed.run_id) == str(wake["run_id"])
    resolver = production[3]
    context = resolver.resolve(
        claimed.run_id, scope, lease_owner=claimed.lease_owner, run_version=claimed.run_version
    )
    assert context.identity.authority_context["manager_wakeup_kind"] == "morning_check"
    return report, (services, claimed, scope, resolver, production[4], context, value)


def test_the_tick_opens_todays_check_once_for_the_store_the_owner_turned_on(production):
    services = morning_services(production)
    value = production[-1]
    admin = value["admin"]
    assert (
        admin.execute("SELECT count(*) n FROM agent_manager_morning_settings").fetchone()["n"] == 1
    ), "the owner's own setting; the tick creates none"
    report, _ = tick_the_check(production, services)
    assert report.runs == 1
    assert (
        admin.execute("SELECT count(*) n FROM agent_manager_morning_settings").fetchone()["n"] == 1
    )
    due_pass = build_native_due_pass(services, worker_id="tick-worker", salt_version="morning-v1")
    again = due_pass(value["access"].tenant_id)
    assert again.runs == 0, "the second tick of the same day opens nothing"
    assert admin.execute("SELECT count(*) n FROM agent_manager_morning_days").fetchone()["n"] == 1
    [day] = admin.execute("SELECT business_date,outcome FROM agent_manager_morning_days").fetchall()
    assert day["business_date"] == kst_date(datetime.now(UTC)) and day["outcome"] == "opened"


def test_a_store_whose_owner_never_turned_it_on_gets_no_check_from_the_tick(production):
    services = native_services(production)
    value = production[-1]
    days = PostgresManagerMorningDays(
        services.operational_sources,
        services.wakeups._runs,
        retention_policy_ref="retention:morning-check-graph",
        retention_seconds=14 * 86400,
    )
    services = replace(services, morning_days=days)
    due_pass = build_native_due_pass(services, worker_id="tick-worker", salt_version="morning-v1")
    report = due_pass(value["access"].tenant_id)
    assert report.runs == 0
    admin = value["admin"]
    settings_count = admin.execute("SELECT count(*) n FROM agent_manager_morning_settings")
    assert settings_count.fetchone()["n"] == 0
    assert admin.execute("SELECT count(*) n FROM agent_manager_morning_days").fetchone()["n"] == 0
    # An owner who saved it but left it off gets nothing either.
    save(
        value,
        PostgresManagerMorningSettings(value["app"]),
        value["conversation"].store_ids[0],
        enabled=False,
        basis_confirmed=False,
    )
    assert due_pass(value["access"].tenant_id).runs == 0
    assert admin.execute("SELECT count(*) n FROM agent_manager_morning_days").fetchone()["n"] == 0


def test_the_check_records_a_result_in_the_app_and_creates_no_external_effect(production):
    services = morning_services(production)
    admin = production[-1]["admin"]
    _, check_run = tick_the_check(production, services)
    claimed, context = check_run[1], check_run[5]
    [day] = admin.execute("SELECT * FROM agent_manager_morning_days").fetchall()
    child_id = str(day["child_case_id"])
    gateway, calls = gateway_for(
        check_run,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "check-read"),)),
            ("", (ModelToolCall("record_result", {"summary": RESULT_BODY}, "check-record"),)),
            ("", (ModelToolCall("manager_answer", {"text": RESULT_BODY}, "check-answer"),)),
            (RESULT_BODY, ()),
        ],
    )
    done = drive(check_run, gateway)
    assert done.done and done.termination_reason == "completed" and len(calls) == 4
    system = "\n".join(
        str(m.get("content", ""))
        for m in gateway.requests[0].raw_payload["messages"]
        if m.get("role") == "system"
    )
    assert '"input_kind": "morning_check"' in system
    assert f'"business_date": "{day["business_date"]}"' in system and child_id in system
    [receipt] = admin.execute(
        "SELECT action,terminal,case_id FROM agent_manager_case_tool_receipts WHERE run_id=%s",
        (claimed.run_id,),
    ).fetchall()
    assert receipt["action"] == "record_result" and not receipt["terminal"]
    assert str(receipt["case_id"]) == child_id
    assert (
        admin.execute(
            "SELECT count(*) n FROM agent_manager_operational_outputs WHERE run_id=%s",
            (claimed.run_id,),
        ).fetchone()["n"]
        == 1
    )
    assert context.identity.caller_actor_id == production[-1]["access"].actor_id
    assert external_effects(production[-1]) == dict.fromkeys(EXTERNAL_TABLES, 0)


def test_a_check_that_needs_the_owner_asks_in_the_app_and_creates_no_external_effect(production):
    services = morning_services(production)
    admin = production[-1]["admin"]
    _, check_run = tick_the_check(production, services)
    [day] = admin.execute("SELECT * FROM agent_manager_morning_days").fetchall()
    gateway, calls = gateway_for(
        check_run,
        [("", (ModelToolCall("ask_owner", {"question": QUESTION}, "check-question"),))],
    )
    outcome = drive(check_run, gateway)
    assert outcome.done and len(calls) == 1
    child = admin.execute(
        "SELECT lifecycle,user_attention FROM manager_cases WHERE case_id=%s",
        (str(day["child_case_id"]),),
    ).fetchone()
    assert child["lifecycle"] == CaseLifecycle.NEEDS_TAKEOVER.value
    assert child["user_attention"].lower() == "decision"
    expected_effects = dict.fromkeys(EXTERNAL_TABLES, 0)
    expected_effects["notification_deliveries"] = 1
    assert external_effects(production[-1]) == expected_effects
    [notice] = admin.execute("SELECT * FROM notification_deliveries").fetchall()
    assert notice["channel"] == "app"
    assert notice["target_ref"] == production[-1]["access"].actor_id
    assert notice["target_ref"] != check_run[5].identity.actor_id
    assert notice["published_at"] and notice["read_at"] is None and notice["reached_at"] is None
    [setting] = admin.execute("SELECT state,epoch FROM agent_manager_morning_settings").fetchall()
    assert (setting["state"], setting["epoch"]) == ("on", 1), "one question never turns it off"


def test_a_morning_check_cannot_force_completion_or_schedule_without_a_result(production):
    services = morning_services(production)
    admin = production[-1]["admin"]
    _, check_run = tick_the_check(production, services)
    context = check_run[5]
    [day] = admin.execute("SELECT child_case_id FROM agent_manager_morning_days").fetchall()
    case_id = str(day["child_case_id"])
    with pytest.raises(PermissionDenied):
        services.followups.complete_case(context, case_id, "forced-complete")
    commitments = admin.execute("SELECT count(*) n FROM agent_wakeup_commitments").fetchone()["n"]
    with pytest.raises(IllegalTransition, match="only a monitoring case schedules"):
        services.followups.schedule_check(
            context, case_id, datetime.now(UTC) + timedelta(days=1), "forced-next"
        )
    assert (
        admin.execute("SELECT count(*) n FROM agent_wakeup_commitments").fetchone()["n"]
        == commitments
    ), "a refused check registers no later wake"
    assert external_effects(production[-1]) == dict.fromkeys(EXTERNAL_TABLES, 0)


def test_turning_it_off_after_the_run_started_rejects_its_next_tool_call(production):
    services = morning_services(production)
    value = production[-1]
    _, check_run = tick_the_check(production, services)
    context = check_run[5]
    [day] = (
        value["admin"].execute("SELECT child_case_id FROM agent_manager_morning_days").fetchall()
    )
    from src.application.use_cases.product_actions import ProductIdentity

    access = value["access"]
    PostgresManagerMorningSettings(value["app"]).change(
        ProductIdentity(access.tenant_id, access.actor_id, access.role),
        store_id=context.identity.store_id,
        enabled=False,
        check_minute=None,
        monthly_budget_krw=None,
        basis_confirmed=False,
        expected_version=1,
        expected_epoch=1,
        idempotency_key="off-during-run",
    )
    with pytest.raises(PermissionDenied):
        services.operational_sources.assert_current(context)
    with pytest.raises(PermissionDenied):
        services.followups.record_result(context, str(day["child_case_id"]), RESULT_BODY, "late")
    assert MORNING_POLICY_REF
