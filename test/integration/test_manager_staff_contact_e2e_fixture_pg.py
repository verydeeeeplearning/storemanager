"""PLAN_70 7.4/7.5/decision 7 browser flow: the e2e fixture and the fixed browser model, on real PG.

The Playwright spec (`e2e/manager/tests/agent-staff-contact.spec.ts`) cannot run in this stream, so
this test proves the pieces it relies on against the same product code:

- `e2e/manager/fixtures/staff_contact.py` seeds a vacancy the native contact tool accepts, twice
  in a row without a conflict (one weekly cycle).
- The fixed browser model (`Plan70DemoGateway`) reads the REAL operational input of the accepted
  F03 Case run and produces the exact `manager_prepare_staff_contact` arguments the tool accepts.
- The fixture's clock instants lie inside the reviewed window, hold the approved contact at night,
  and release exactly once as in-app delivery only; its read-only probe reports that state.

The only replaced object is the DB clock function, as in `test_manager_staff_contact_native_pg.py`.
"""

import importlib.util
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep
from types import SimpleNamespace

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from scripts.dev.manager_plan70_demo import Plan70DemoGateway
from src.application.use_cases.manager_staff_contact import ManagerStaffContacts
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_staff_contact import StaffContactRequest
from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.composition import parts
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = [pytest.mark.integration, pytest.mark.security]

_FIXTURE = Path(__file__).resolve().parents[2] / "e2e" / "manager" / "fixtures" / "staff_contact.py"


def load_fixture():
    spec = importlib.util.spec_from_file_location("p7g_staff_contact_fixture", _FIXTURE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def cli(fixture, capsys, *argv):
    """Run the fixture's own command line entry and parse what the browser harness would parse."""
    capsys.readouterr()
    fixture.main(list(argv))
    return json.loads(capsys.readouterr().out)


def test_seeded_vacancy_gateway_arguments_hold_at_night_and_release_as_in_app_only(
    proposed_env, monkeypatch, capsys
):
    fixture = load_fixture()
    admin_dsn, app_dsn = (
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
        ),
        os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos"),
    )
    repository, _original, env, _state, cases = proposed_env
    admin, app, access = env["admin"], env["app"], env["access"]
    tenant, store = access.tenant_id, env["conversation"].store_ids[0]
    owner = ProductIdentity(tenant, access.actor_id, access.role, store)
    schedules = PostgresScheduleService(app)
    # The command line is guarded to the named E2E database; this test database stands in for it.
    monkeypatch.setattr(fixture, "guard_plan70_dsn", lambda dsn: None)
    monkeypatch.setattr(
        fixture,
        "connect",
        lambda dsn, row_factory=None: psycopg.connect(dsn, row_factory=row_factory),
    )
    monkeypatch.setattr(fixture, "DEV_TENANT_ID", tenant)
    monkeypatch.setattr(fixture, "DEV_STORE_ID", store)
    monkeypatch.setattr(fixture, "DEV_ACTOR_ID", access.actor_id)
    admin.execute(
        "INSERT INTO tenant_policies(tenant_id,allowed_tools) VALUES (%s,%s) "
        "ON CONFLICT (tenant_id) DO UPDATE SET allowed_tools=EXCLUDED.allowed_tools, "
        "effect_kill_switch=false",
        (tenant, Jsonb(["manager_prepare_staff_contact"])),
    )
    # A first seed is noise from an earlier browser run; the second must reuse the weekly cycle.
    fixture.seed_vacancy(admin, schedules, tenant=tenant, store=store, owner_id=access.actor_id)
    seeded = cli(fixture, capsys, "seed", admin_dsn, app_dsn)
    assert len(seeded["recipient_ids"]) == 2
    assert admin.execute("SELECT count(*) AS n FROM schedule_cycles").fetchone()["n"] == 1

    # The fixed model proposes exactly this accepted-intent declaration for the marked message.
    tag = "p7gpg"
    marker = (
        f"[contact {tag} vacancy={seeded['vacancy_id']} "
        f"to={','.join(seeded['recipient_ids'])} day={seeded['day']}]"
    )
    gateway = Plan70DemoGateway({"APP_ENV": "dev"})
    proposal = gateway.complete(
        SimpleNamespace(
            request_id="p7g-proposal",
            raw_payload={"messages": [{"role": "user", "content": f"연락해 주세요. {marker}"}]},
            tool_schemas=tuple(
                {"function": {"name": name}}
                for name in ("manager_answer", "manager_propose_intents")
            ),
        ),
        None,
        None,
    )
    [item] = proposal.tool_calls[0].arguments["items"]
    due = datetime.now(UTC) + timedelta(seconds=3)  # the browser waits 30 s; the test does not
    receipt = repository.confirm(
        reviews(
            propose(
                proposed_env,
                items=(
                    AutonomousIntentDeclaration(
                        AutonomousIntentKind.CHECK,
                        item["feature_id"],
                        item["work_summary"],
                        due_at=due,
                        business_date=datetime.fromisoformat(item["business_date"]).date(),
                    ),
                ),
            )
        ),
        access,
        idempotency_key="accept-p7g-f03",
    )
    outcome = receipt.outcomes[0]
    sources = PostgresManagerAgentOperationalSources(
        app, access_resolver=PostgresManagerConversationAccess(app), input_ttl_seconds=120
    )
    ledger = PostgresWakeupLedger(app)
    tools = PostgresManagerAgentFollowups(
        app,
        operational_sources=sources,
        cases=cases,
        ledger=ledger,
        work_sources=PostgresManagerWorkSources(app, expected_grant_sources=("bizinfo",)),
        retention_policy_ref="retention:followup:test",
        retention_seconds=86400,
    )
    scope = GucTenantScope(access.tenant_id, access.actor_id, access.role)
    with app() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            assert (
                tools.activate_accepted_check_in_transaction(
                    cur, snapshot_id=outcome.snapshot_id, access=access
                )
                is not None
            )
    sleep(max(0, (due - datetime.now(UTC)).total_seconds()) + 0.05)
    [claim] = PostgresManagerWakeupClaims(app, purpose=CASE_AGENT_FOLLOWUP).claim_due(
        access.tenant_id, owner="due-worker", lease_seconds=120, limit=1, max_attempts=3
    )
    allocated = PostgresManagerAgentCaseWakeups(
        sources, repository._wakeups._runs, ledger=ledger
    ).ensure_due(claim, owner="due-worker", salt_version="manager-routing-v1")
    context = claimed_context(env, allocated.run_id, scope)

    # The fixed model reads the REAL operational input of that run and prepares the one contact.
    operational_input = sources.load_input(context)
    names = ("manager_answer", "record_result", "schedule_check", "manager_prepare_staff_contact")
    step = gateway.complete(
        SimpleNamespace(
            request_id="p7g-run",
            raw_payload={"messages": [{"role": "system", "content": operational_input}]},
            tool_schemas=tuple({"function": {"name": name}} for name in names),
        ),
        None,
        None,
    )
    [call] = step.tool_calls
    assert call.name == "manager_prepare_staff_contact"
    contact_owner = parts.build_manager_staff_contacts(conn_factory=app, schedules=schedules)
    native = contact_owner
    native._sources = sources
    service = ManagerStaffContacts(native, assert_current=sources.assert_current)
    arguments = call.arguments
    prepared = service.prepare(
        context,
        StaffContactRequest(
            vacancy_id=arguments["vacancy_id"],
            recipient_ids=tuple(arguments["recipient_ids"]),
            message=arguments["message"],
            ends_at=datetime.fromisoformat(arguments["ends_at"]),
        ),
        call.call_id,
    )
    assert prepared.recipient_count == 2 and prepared.case_id == outcome.case_id

    before = cli(fixture, capsys, "probe", admin_dsn, outcome.case_id)
    assert before["prepared"] and before["approval"]["status"] == "pending"
    assert before["preparation"]["message"] == arguments["message"]
    assert sorted(before["preparation"]["recipient_ids"]) == sorted(seeded["recipient_ids"])
    assert before["grants"] == 0 and before["steps"] == []
    assert before["deliveries_by_channel"] == {} and before["receipts"] == 0

    # The owner approves in the browser; the run itself ended before that.
    approvals = PostgresProductApprovalService(app, manager_contact_owner=contact_owner)
    row = admin.execute(
        "SELECT preview_hash FROM approval_requests WHERE id=%s", (prepared.approval_request_id,)
    ).fetchone()
    approvals.decide(
        owner, f"approval:{prepared.approval_request_id}", "approve", row["preview_hash"]
    )
    admin.execute("UPDATE graph_runs SET status='completed' WHERE run_id=%s", (prepared.run_id,))
    worker = parts.build_aggregate_saga_worker(app)

    window_start = datetime.fromisoformat(before["preparation"]["window_start"])
    window_end = datetime.fromisoformat(before["preparation"]["window_end"])
    case = outcome.case_id
    try:
        night = datetime.fromisoformat(
            cli(fixture, capsys, "clock", admin_dsn, "night", case)["clock"]
        )
        assert window_start <= night < window_end
        assert worker.dispatch(scope, worker_id="p7g:night") == 0
        held = cli(fixture, capsys, "probe", admin_dsn, case)
        assert held["grants"] == 1 and len(held["steps"]) == 2
        assert {s["status"] for s in held["steps"]} == {"pending"}
        assert {s["attempt_count"] for s in held["steps"]} == {0}
        assert held["deliveries_by_channel"] == {} and held["receipts"] == 0
        release = datetime.fromisoformat(
            cli(fixture, capsys, "clock", admin_dsn, "release", case)["clock"]
        )
        assert night < release < window_end
        restarted = parts.build_aggregate_saga_worker(app)
        assert restarted.dispatch(scope, worker_id="p7g:morning") == 2
        done = cli(fixture, capsys, "probe", admin_dsn, case)
        assert done["deliveries_by_channel"] == {"app": 2}
        assert [d["target_ref"] for d in done["deliveries"]] == [
            f"staff:{staff}" for staff in sorted(seeded["recipient_ids"])
        ]
        assert {d["channel"] for d in done["deliveries"]} == {"app"}
        assert {s["status"] for s in done["steps"]} == {"completed"}
        assert done["receipts"] == 2 and done["non_saga_outbox"] == 0
        day = datetime.fromisoformat(cli(fixture, capsys, "clock", admin_dsn, "day", case)["clock"])
        assert window_start <= day < window_end
    finally:
        assert cli(fixture, capsys, "clock", admin_dsn, "restore") == {"clock": "database"}
