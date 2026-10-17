"""PLAN_70 7.4/7.5 browser flow through the ACTUAL manager graph, then approval, hold and release.

`test_manager_staff_contact_e2e_fixture_pg.py` calls the contact service directly. The browser run
reaches it through the real LangGraph driver and the tool-policy middleware, and the run then
ends. This test drives the same fixed browser model through that real graph, so it answers what
the service-level test cannot:

- the model's contact arguments pass the real tool schema and policy envelope;
- the contact tool settles the due commitment the run was opened for (ctp). A real model may
  finish the run without `schedule_check`, `complete_case` or any other settling tool. The
  production tick's NEXT due pass must then still not hand the Case to a human, because a handover
  cancels the pending approval. The `without_schedule_check` case runs that script, the
  `with_schedule_check` case runs the script that also schedules its own next check (the second
  schedule supersedes the first, so one promise stays active), and the control disables the
  settlement to show the exact cancellation the settlement prevents;
- the tail of the run keeps the approval's Case-version chain valid, so the owner can still
  approve afterwards;
- the approved contact is then held at night and released once, in-app only.

The only replaced object is the DB clock function, through the fixture's own command line.
"""

import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from types import SimpleNamespace

import psycopg
import pytest
from scripts.dev.manager_plan70_demo import Plan70DemoGateway
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import ManagerIntentReview
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.composition import parts
from src.infrastructure.composition.manager_agent import build_native_due_pass
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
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
from test.integration.test_manager_native_round_graph_pg import (
    finish_the_proposal_run,
    native_services,
)
from test.integration.test_manager_staff_contact_e2e_fixture_pg import cli, load_fixture

pytestmark = [pytest.mark.integration, pytest.mark.security]


def demo_request(messages, names):
    return SimpleNamespace(
        request_id="p7g-contact-graph",
        raw_payload={"messages": messages},
        tool_schemas=tuple({"function": {"name": name}} for name in names),
    )


@pytest.mark.parametrize(
    "mode",
    ["with_schedule_check", "without_schedule_check", "settlement_disabled_control"],
)
def test_marked_contact_runs_the_real_graph_keeps_its_approval_and_holds_until_morning(
    production, monkeypatch, capsys, mode
):
    settles = mode != "settlement_disabled_control"
    if mode != "with_schedule_check":
        # The run prepares, records and answers, and never calls a settling tool of its own.
        original = Plan70DemoGateway._contact_step
        monkeypatch.setattr(
            Plan70DemoGateway,
            "_contact_step",
            staticmethod(
                lambda contact, finished, follow_up=True: original(
                    contact, finished, follow_up=False
                )
            ),
        )
    if not settles:
        monkeypatch.setattr(
            PostgresManagerAgentFollowups,
            "settle_followup_for_pending_contact",
            lambda self, *args, **kwargs: None,
        )
    fixture = load_fixture()
    value = production[-1]
    admin, app, access = value["admin"], value["app"], value["access"]
    tenant, store = access.tenant_id, value["conversation"].store_ids[0]
    admin_dsn = os.environ.get(
        "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
    )
    monkeypatch.setattr(fixture, "guard_plan70_dsn", lambda dsn: None)
    monkeypatch.setattr(
        fixture,
        "connect",
        lambda dsn, row_factory=None: psycopg.connect(dsn, row_factory=row_factory),
    )
    monkeypatch.setattr(fixture, "DEV_TENANT_ID", tenant)

    services = native_services(production)
    schedules = PostgresScheduleService(app)
    contact_owner = parts.build_manager_staff_contacts(conn_factory=app, schedules=schedules)
    services = replace(services, staff_contacts=contact_owner)
    followups = services.followups
    # Acceptance of a CHECK registers its time exactly as the composition's hook does.
    services.intents._repository._accepted_check_activation = lambda cur, snapshot_id, access: (
        followups.activate_accepted_check_in_transaction(
            cur, snapshot_id=snapshot_id, access=access
        )
    )
    seeded = fixture.seed_vacancy(
        admin, schedules, tenant=tenant, store=store, owner_id=access.actor_id
    )
    tag = "p7ggraph"
    marker = (
        f"[contact {tag} vacancy={seeded['vacancy_id']} "
        f"to={','.join(seeded['recipient_ids'])} day={seeded['day']}]"
    )

    # 1. The fixed model's proposal for the marked message goes through the real proposal graph.
    demo = Plan70DemoGateway({"APP_ENV": "dev"})
    [call] = demo.complete(
        demo_request(
            [{"role": "user", "content": f"연락해 주세요. {marker}"}],
            ("manager_answer", "manager_propose_intents"),
        ),
        None,
        None,
    ).tool_calls
    arguments = json.loads(json.dumps(call.arguments))
    due = datetime.now(UTC) + timedelta(seconds=20)  # the browser waits 30 s
    arguments["items"][0]["due_at"] = due.isoformat()
    proposal, _ = gateway_for(
        production,
        [
            ("", (ModelToolCall("manager_propose_intents", arguments, "draft-f03"),)),
            ("", (ModelToolCall("manager_answer", {"text": "연락 확인 초안입니다."}, "answer"),)),
            ("연락 확인 초안입니다.", ()),
        ],
    )
    assert drive(production, proposal).termination_reason == "completed"
    owner = ProductIdentity(tenant, access.actor_id, "owner", store)
    [review] = services.intents.review_drafts(owner, value["message"].message_id)
    draft = review.draft
    receipt = services.intents.confirm(
        owner,
        (
            ManagerIntentReview(
                draft.intent_id,
                draft.version,
                draft.version,
                intent_preview_hash(draft),
                draft.payload.target_refs,
            ),
        ),
        idempotency_key="accept-f03-graph",
    )
    case_id = receipt.outcomes[0].case_id
    finish_the_proposal_run(production)

    # 2. At the reviewed time the composition's due pass opens the Case's run.
    sleep(max(0, (due - datetime.now(UTC)).total_seconds()) + 0.2)
    due_pass = build_native_due_pass(services, worker_id="tick-worker", salt_version="round-v1")
    deadline, report = monotonic() + 30, None
    while monotonic() < deadline:
        report = due_pass(tenant)
        if report.runs:
            break
        sleep(0.2)
    assert report is not None and report.runs == 1, report
    [wake] = admin.execute(
        "SELECT run_id,acting_for_actor_id,acting_for_role FROM agent_manager_wakeups "
        "WHERE kind='scheduled'"
    ).fetchall()
    scope = GucTenantScope(tenant, str(wake["acting_for_actor_id"]), wake["acting_for_role"])
    [claimed] = PostgresRunQueue(app, lease_seconds=900).claim_due("contact-graph", scope)
    assert str(claimed.run_id) == str(wake["run_id"])
    resolver = production[3]
    context = resolver.resolve(
        claimed.run_id, scope, lease_owner=claimed.lease_owner, run_version=claimed.run_version
    )
    run = (services, claimed, scope, resolver, production[4], context, value)

    # 3. The fixed model runs the REAL graph: prepare, record, (schedule the next check), answer.
    done = drive(run, Plan70DemoGateway({"APP_ENV": "dev"}))
    assert done.done and done.termination_reason == "completed"
    actions = admin.execute(
        "SELECT action,terminal FROM agent_manager_case_tool_receipts "
        "WHERE run_id=%s ORDER BY created_at",
        (claimed.run_id,),
    ).fetchall()
    settle = [("schedule_check", False)]  # the contact tool's own settlement receipt
    expected = {
        "with_schedule_check": [*settle, ("record_result", False), ("schedule_check", False)],
        "without_schedule_check": [*settle, ("record_result", False)],
        "settlement_disabled_control": [("record_result", False)],
    }[mode]
    assert [(r["action"], r["terminal"]) for r in actions] == expected
    followups_now = admin.execute(
        "SELECT status,reason_code,due_at FROM agent_wakeup_commitments "
        "WHERE subject_id=%s AND purpose='case_agent_followup' ORDER BY created_at",
        (case_id,),
    ).fetchall()
    active = [r for r in followups_now if r["status"] == "active"]
    assert len(active) == 1  # one promise at any time; each settlement supersedes the one before
    case_row = admin.execute(
        "SELECT lifecycle,next_check_at FROM manager_cases WHERE case_id=%s", (case_id,)
    ).fetchone()
    assert (
        case_row["lifecycle"] == "monitoring" and case_row["next_check_at"] == active[0]["due_at"]
    )
    if settles:
        wait = [r for r in followups_now if r["reason_code"] == "contact_approval_wait"]
        assert len(wait) == 1
        if mode == "without_schedule_check":
            # The promise waits for the approval until the contact window (36 h) ends.
            assert active == wait
            left = active[0]["due_at"] - datetime.now(UTC)
            assert timedelta(hours=35) < left <= timedelta(hours=36)
        else:
            assert wait[0]["status"] == "superseded"
            assert active[0]["reason_code"] == "agent_next_check"
    # The outer runtime ends the run; the test ends the same run through the canonical state CAS.
    admin.execute("UPDATE graph_runs SET status='running' WHERE run_id=%s", (claimed.run_id,))
    state = resolver._run_store.load(claimed.run_id, scope)
    resolver._run_store.compare_and_set(state, "completed", scope)

    # The production tick's next due pass sees the ended run. A run whose commitment was settled
    # (by the contact tool, and again by schedule_check when the model calls it) is left alone;
    # one that was not is handed to a human, and that handover cancels the approval request the
    # run just created.
    after = due_pass(tenant)
    handovers = [outcome for _, outcome in after.outcomes if outcome.startswith("handover:")]
    if not settles:
        assert handovers == ["handover:attempt_limit"] and after.quarantined == 1
        cancelled = cli(fixture, capsys, "probe", admin_dsn, case_id)
        assert cancelled["approval"]["status"] == "cancelled"
        return
    assert handovers == [] and after.quarantined == 0 and after.errors == ()

    prepared = cli(fixture, capsys, "probe", admin_dsn, case_id)
    assert prepared["prepared"] and prepared["run_status"] == "completed"
    assert prepared["approval"]["status"] == "pending" and prepared["grants"] == 0
    assert prepared["steps"] == [] and prepared["deliveries"] == []
    assert sorted(prepared["preparation"]["recipient_ids"]) == sorted(seeded["recipient_ids"])
    assert prepared["preparation"]["message"].endswith(f"({tag})")

    # 4. The owner approves AFTER the run ended; the run's own receipts keep the approval valid.
    approvals = PostgresProductApprovalService(app, manager_contact_owner=contact_owner)
    approval_id = prepared["approval"]["id"]
    preview_hash = admin.execute(
        "SELECT preview_hash FROM approval_requests WHERE id=%s", (approval_id,)
    ).fetchone()["preview_hash"]
    approvals.decide(owner, f"approval:{approval_id}", "approve", preview_hash)
    approved = cli(fixture, capsys, "probe", admin_dsn, case_id)
    assert approved["approval"]["status"] == "approved" and approved["grants"] == 1
    assert len(approved["steps"]) == 2

    # 5. Night holds everything; morning sends once, in-app only.
    worker = parts.build_aggregate_saga_worker(app)
    tick_scope = GucTenantScope(tenant)  # the production tick dispatches per tenant, no actor
    try:
        cli(fixture, capsys, "clock", admin_dsn, "night", case_id)
        assert worker.dispatch(tick_scope, worker_id="p7g:graph-night") == 0
        held = cli(fixture, capsys, "probe", admin_dsn, case_id)
        assert held["deliveries"] == [] and held["receipts"] == 0
        assert {s["attempt_count"] for s in held["steps"]} == {0}
        cli(fixture, capsys, "clock", admin_dsn, "release", case_id)
        assert (
            parts.build_aggregate_saga_worker(app).dispatch(tick_scope, worker_id="p7g:graph-am")
            == 2
        )
        done_probe = cli(fixture, capsys, "probe", admin_dsn, case_id)
        assert done_probe["deliveries_by_channel"] == {"app": 2}
        assert done_probe["receipts"] == 2 and done_probe["non_saga_outbox"] == 0
        assert (
            parts.build_aggregate_saga_worker(app).dispatch(tick_scope, worker_id="p7g:again") == 0
        )
    finally:
        assert cli(fixture, capsys, "clock", admin_dsn, "restore") == {"clock": "database"}
