"""PLAN_70 7.4/7.5/7.7 + decision 7: one native staff contact per run, held 22:00-08:00 KST.

Real native F03 CHECK Case and run -> `manager_prepare_staff_contact` -> human approval -> the
existing aggregate saga and APP publisher. The only replaced object is the DB clock function
`app.staff_contact_dispatch_now()`, which tests set to a fixed instant (no wall-clock dependence).
No external channel exists in this path; the observable effect is `notification_deliveries`.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import sleep
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation, RaiseException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.application.use_cases.manager_staff_contact import ManagerStaffContacts
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.manager_staff_contact import StaffContactRequest
from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.korea_time import KST
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.api.schedules import (
    CreateScheduleCycleBody,
    PostgresScheduleService,
    PutAvailabilityBody,
)
from src.infrastructure.composition import parts
from src.infrastructure.kernel.approval_reader import ApprovalStateConflict
from src.infrastructure.outbox.aggregate_dispatch import AggregateSagaWorker
from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_staff_contact import PostgresManagerStaffContacts
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.manager_case_control import PostgresManagerCaseControlCoordinator
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = [pytest.mark.integration, pytest.mark.security]

MESSAGE = "내일 대체 근무가 가능한지 직원 화면에서 응답해 주세요."


def kst(day, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=KST)


def at(item, hour: int, minute: int = 0) -> datetime:
    """First instant at or after the reviewed window start with this Korean wall-clock time."""
    start = item.request.starts_at.astimezone(KST)
    candidate = start.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate if candidate >= start else candidate + timedelta(days=1)


def following(moment: datetime, hour: int, minute: int = 0) -> datetime:
    """First instant strictly after `moment` with this Korean wall-clock time."""
    candidate = moment.astimezone(KST).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate if candidate > moment else candidate + timedelta(days=1)


def set_clock(admin, instant: datetime | None) -> None:
    """Replace the native dispatch clock (schema owner only); `None` restores the DB clock."""
    body = "clock_timestamp()" if instant is None else f"'{instant.isoformat()}'::timestamptz"
    admin.execute(
        "CREATE OR REPLACE FUNCTION app.staff_contact_dispatch_now() RETURNS timestamptz "
        f"LANGUAGE sql VOLATILE SET search_path = pg_catalog, public, app AS $$ SELECT {body} $$"
    )


def count(admin, table: str, where: str = "true") -> int:
    # Table and predicate are test-owned constants, never request values.
    return admin.execute(f"SELECT count(*) AS n FROM {table} WHERE {where}").fetchone()["n"]


@pytest.fixture
def native_contact(proposed_env):
    repository, _original, env, _state, cases = proposed_env
    admin, app, access = env["admin"], env["app"], env["access"]
    tenant, store = access.tenant_id, env["conversation"].store_ids[0]
    owner = ProductIdentity(tenant, access.actor_id, access.role, store)
    schedules = PostgresScheduleService(app)
    # The tenant's current tool allowance is a dispatch-time check of the aggregate saga.
    admin.execute(
        "INSERT INTO tenant_policies(tenant_id,allowed_tools) VALUES (%s,%s) "
        "ON CONFLICT (tenant_id) DO UPDATE SET allowed_tools=EXCLUDED.allowed_tools, "
        "effect_kill_switch=false",
        (tenant, Jsonb(["manager_prepare_staff_contact"])),
    )
    recipients = tuple(sorted(str(uuid4()) for _ in range(2)))
    absent, shift, attendance, vacancy = (str(uuid4()) for _ in range(4))
    start = (datetime.now(UTC) + timedelta(days=3)).replace(
        hour=0, minute=0, second=0, microsecond=0
    ) + timedelta(hours=1)
    start = kst(start.astimezone(KST).date(), 9)
    end = start + timedelta(hours=4)
    day = start.astimezone(KST).date()
    week = day - timedelta(days=day.weekday())
    cycle = schedules.create_cycle(
        owner,
        CreateScheduleCycleBody(
            store_id=store, week_start=week, timezone="Asia/Seoul", idempotency_key="native:cycle"
        ),
    )
    for staff in (*recipients, absent):
        admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,"
            "self_consent_ref,is_minor) VALUES (%s,%s,%s,'합성 직원','employed','synthetic',false)",
            (str(uuid4()), tenant, staff),
        )
        admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), tenant, staff, store),
        )
        schedules.put_availability(
            ProductIdentity(tenant, staff, "staff", store),
            cycle_id=cycle.id,
            body=PutAvailabilityBody(
                expected_version=0,
                available_windows=[{"start_at": start, "end_at": end}],
                idempotency_key=f"avail:{staff}",
            ),
        )
    admin.execute(
        "INSERT INTO shifts(id,tenant_id,store_id,staff_id,start_at,end_at,break_minutes,status) "
        "VALUES (%s,%s,%s,%s,%s,%s,30,'committed')",
        (shift, tenant, store, absent, start, end),
    )
    admin.execute(
        "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,%s,%s,'confirmed_absence')",
        (attendance, tenant, store, day, absent),
    )
    admin.execute(
        "INSERT INTO schedule_vacancies(id,tenant_id,store_id,affected_shift_id,"
        "attendance_record_id,absence_evidence_ref,staff_id,shift_start_at,shift_end_at,"
        "payload_hash,idempotency_key,detected_by) "
        "VALUES (%s,%s,%s,%s,%s,'synthetic:absence',%s,%s,%s,%s,'native:vacancy',%s)",
        (vacancy, tenant, store, shift, attendance, absent, start, end, "a" * 64, owner.actor_id),
    )

    due = datetime.now(UTC) + timedelta(seconds=3)
    proposal = propose(
        proposed_env,
        items=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.CHECK,
                "F03",
                "결원 대체 근무 확인",
                due_at=due,
                business_date=day,
            ),
        ),
    )
    receipt = repository.confirm(reviews(proposal), access, idempotency_key="accept-native-f03")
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
            promise = tools.activate_accepted_check_in_transaction(
                cur, snapshot_id=outcome.snapshot_id, access=access
            )
    assert promise is not None
    sleep(max(0, (due - datetime.now(UTC)).total_seconds()) + 0.05)
    claims = PostgresManagerWakeupClaims(app, purpose=CASE_AGENT_FOLLOWUP).claim_due(
        access.tenant_id, owner="due-worker", lease_seconds=120, limit=1, max_attempts=3
    )
    assert len(claims) == 1
    allocated = PostgresManagerAgentCaseWakeups(
        sources, repository._wakeups._runs, ledger=ledger
    ).ensure_due(claims[0], owner="due-worker", salt_version="manager-routing-v1")
    context = claimed_context(env, allocated.run_id, scope)

    contact_owner = parts.build_manager_staff_contacts(conn_factory=app, schedules=schedules)
    assert isinstance(contact_owner, PostgresManagerStaffContacts)
    native = contact_owner
    # The tool service re-reads the Case/run through this same operational source owner.
    native._sources = sources
    service = ManagerStaffContacts(native, assert_current=sources.assert_current)
    approvals = PostgresProductApprovalService(app, manager_contact_owner=contact_owner)
    saga = PostgresAggregateSagaService(app)
    worker = parts.build_aggregate_saga_worker(app)
    window_start = datetime.now(UTC)
    request = StaffContactRequest(
        vacancy_id=vacancy,
        recipient_ids=recipients,
        message=MESSAGE,
        starts_at=window_start,
        ends_at=window_start + timedelta(hours=36),
    )
    yield SimpleNamespace(
        env=env,
        admin=admin,
        app=app,
        owner=owner,
        scope=scope,
        context=context,
        service=service,
        tools=tools,
        native=native,
        approvals=approvals,
        saga=saga,
        worker=worker,
        request=request,
        recipients=recipients,
        vacancy=vacancy,
        case_id=outcome.case_id,
        cases=cases,
        day=day,
    )
    set_clock(admin, None)


def prepare(item, call="call-1", request=None):
    return item.service.prepare(item.context, request or item.request, call)


def approval_row(item, approval_id):
    return item.admin.execute(
        "SELECT * FROM approval_requests WHERE id=%s", (approval_id,)
    ).fetchone()


def approve(item, prepared):
    row = approval_row(item, prepared.approval_request_id)
    item.approvals.decide(
        item.owner, f"approval:{prepared.approval_request_id}", "approve", row["preview_hash"]
    )
    # The native run ends by itself in production; the test ends the same run row.
    item.admin.execute(
        "UPDATE graph_runs SET status='completed' WHERE run_id=%s", (prepared.run_id,)
    )


def bump_case(item):
    """A Case change that is not a receipt of the producer run."""
    lifecycle = item.admin.execute(
        "SELECT lifecycle FROM manager_cases WHERE case_id=%s", (item.case_id,)
    ).fetchone()["lifecycle"]
    target = "executing" if lifecycle != "executing" else "monitoring"
    item.admin.execute(
        "UPDATE manager_cases SET lifecycle=%s, version=version+1, updated_at=clock_timestamp() "
        "WHERE case_id=%s",
        (target, item.case_id),
    )


def pending_steps(item):
    return item.admin.execute(
        "SELECT step_id,status,attempt_count,not_before,execute_before,started_at "
        "FROM approved_action_steps ORDER BY step_index"
    ).fetchall()


# --------------------------------------------------------------------------- 7.4 preparation


def test_preparation_stages_one_pending_approval_and_sends_nothing(native_contact):
    item = native_contact
    prepared = prepare(item)
    assert prepared.recipient_count == 2 and prepared.case_id == item.case_id
    assert count(item.admin, "manager_staff_contact_preparations") == 1
    row = approval_row(item, prepared.approval_request_id)
    assert row["status"] == "pending"
    assert row["manager_contact_preview"]["schema_version"] == 3
    binding = row["manager_contact_preview"]["native_binding"]
    assert binding["acting_for_actor_id"] == item.owner.actor_id
    assert binding["requester_actor_id"] != item.owner.actor_id  # service principal requests
    assert binding["run_id"] == prepared.run_id
    for table in ("outbox", "approved_action_steps", "notification_deliveries"):
        assert count(item.admin, table) == 0, table
    assert item.worker.dispatch(item.scope, worker_id="native:before-approval") == 0
    assert count(item.admin, "notification_deliveries") == 0


def test_second_call_in_the_same_run_is_refused_and_replay_returns_the_same(native_contact):
    item = native_contact
    first = prepare(item)
    assert prepare(item) == first  # same tool call replays
    changed = replace(item.request, message="다른 문구입니다.")
    with pytest.raises(ManagerContractConflict):
        prepare(item, "call-2", changed)
    assert count(item.admin, "manager_staff_contact_preparations") == 1
    assert count(item.admin, "approval_requests") == 1


def test_a_different_call_with_the_same_content_is_still_the_runs_one_contact(native_contact):
    item = native_contact
    prepare(item)
    with pytest.raises(ManagerContractConflict):
        prepare(item, "call-2")
    assert count(item.admin, "manager_staff_contact_preparations") == 1


def test_window_without_a_sendable_time_is_refused(native_contact):
    item = native_contact
    night = at(item, 22, 30)
    request = replace(item.request, starts_at=night, ends_at=night + timedelta(hours=2))
    with pytest.raises(InvalidValue):
        prepare(item, request=request)
    assert count(item.admin, "manager_staff_contact_preparations") == 0


def test_case_changed_outside_the_run_receipt_chain_refuses_the_tool(native_contact):
    item = native_contact
    bump_case(item)
    with pytest.raises(PermissionDenied):
        prepare(item)
    assert count(item.admin, "manager_staff_contact_preparations") == 0


# --------------------------------------------------------------------------- approval binding


def test_approval_is_bound_to_its_exact_hash_and_case_version(native_contact):
    item = native_contact
    prepared = prepare(item)
    with pytest.raises(ApprovalStateConflict, match="hash mismatch"):
        item.approvals.decide(
            item.owner, f"approval:{prepared.approval_request_id}", "approve", "0" * 64
        )
    assert count(item.admin, "manager_staff_contact_grants") == 0
    # The Case moves without a receipt of this run: approval can no longer be used.
    bump_case(item)
    row = approval_row(item, prepared.approval_request_id)
    with pytest.raises(ApprovalStateConflict, match="inputs changed"):
        item.approvals.decide(
            item.owner, f"approval:{prepared.approval_request_id}", "approve", row["preview_hash"]
        )
    assert count(item.admin, "manager_staff_contact_grants") == 0
    assert count(item.admin, "outbox") == 0


def test_grant_cannot_name_another_run_or_approval(native_contact):
    item = native_contact
    prepared = prepare(item)
    approve(item, prepared)
    grant = item.admin.execute("SELECT * FROM manager_staff_contact_grants").fetchone()
    assert str(grant["run_id"]) == prepared.run_id
    assert str(grant["approval_request_id"]) == prepared.approval_request_id
    for changes in (
        {"run_id": str(uuid4())},
        {"prepared_hash": "b" * 64},
        {"aggregate_payload_hash": "c" * 64},
    ):
        forged = {**grant, **changes}
        with pytest.raises((CheckViolation, RaiseException)):
            item.admin.execute(
                "INSERT INTO manager_staff_contact_grants(tenant_id,approval_request_id,"
                "preparation_id,run_id,store_id,decided_by,prepared_hash,aggregate_payload_hash) "
                "VALUES (%(tenant_id)s,%(approval_request_id)s,%(preparation_id)s,%(run_id)s,"
                "%(store_id)s,%(decided_by)s,%(prepared_hash)s,%(aggregate_payload_hash)s)",
                forged,
            )
    assert count(item.admin, "manager_staff_contact_grants") == 1


# --------------------------------------------------------------------------- decision 7 hold


def test_approved_contact_waits_through_quiet_hours_then_sends_once_at_0800(native_contact):
    item = native_contact
    prepared = prepare(item)
    approve(item, prepared)
    before = pending_steps(item)
    assert len(before) == 2 and all(s["not_before"] is not None for s in before)

    for offset in (0, 1.5, 5.25, 9 + 59 / 60):
        moment = at(item, 22, 0) + timedelta(hours=offset)
        set_clock(item.admin, moment)
        assert item.worker.dispatch(item.scope, worker_id=f"native:quiet-{offset}") == 0
    assert count(item.admin, "notification_deliveries") == 0
    assert count(item.admin, "manager_staff_contact_receipts") == 0
    after = pending_steps(item)
    assert [s["not_before"] for s in after] == [s["not_before"] for s in before]  # not changed
    assert all(s["status"] == "pending" and s["attempt_count"] == 0 for s in after)

    set_clock(item.admin, following(at(item, 22, 0), 8, 0))
    restarted = parts.build_aggregate_saga_worker(item.app)  # a new process after the hold
    assert restarted.dispatch(item.scope, worker_id="native:morning") == 2
    assert count(item.admin, "notification_deliveries", "channel='app'") == 2
    assert count(item.admin, "manager_staff_contact_receipts", "result='app_available'") == 2
    again = parts.build_aggregate_saga_worker(item.app)
    assert again.dispatch(item.scope, worker_id="native:replay") == 0
    assert count(item.admin, "notification_deliveries") == 2
    channels = item.admin.execute("SELECT DISTINCT channel FROM notification_deliveries").fetchall()
    assert [c["channel"] for c in channels] == ["app"]


def test_contact_in_daytime_is_sent_without_waiting(native_contact):
    item = native_contact
    prepared = prepare(item)
    approve(item, prepared)
    set_clock(item.admin, at(item, 12, 0))
    assert item.worker.dispatch(item.scope, worker_id="native:day") == 2
    assert count(item.admin, "notification_deliveries") == 2


def test_hold_that_starts_after_the_claim_defers_without_spending_the_send(native_contact):
    item = native_contact
    prepared = prepare(item)
    approve(item, prepared)

    class FlipsToQuietAfterClaim(PostgresAggregateSagaService):
        def claim_next(self, scope, **kwargs):
            claim = super().claim_next(scope, **kwargs)
            if claim is not None:
                set_clock(item.admin, at(item, 21, 59) + timedelta(minutes=6))
            return claim

    base = item.worker
    racing = AggregateSagaWorker(FlipsToQuietAfterClaim(item.app), base._registry, base._authorizer)
    set_clock(item.admin, at(item, 21, 59))
    assert racing.dispatch(item.scope, worker_id="native:race") == 0
    assert count(item.admin, "notification_deliveries") == 0
    steps = pending_steps(item)
    assert all(s["started_at"] is None and s["attempt_count"] == 0 for s in steps)
    assert count(item.admin, "manager_staff_contact_deferrals") >= 1
    release = item.admin.execute(
        "SELECT release_at, will_expire FROM manager_staff_contact_deferrals LIMIT 1"
    ).fetchone()
    assert release["release_at"] == following(at(item, 21, 59), 8, 0)
    assert release["will_expire"] is False
    set_clock(item.admin, following(at(item, 21, 59), 8, 0) + timedelta(minutes=1))
    assert base.dispatch(item.scope, worker_id="native:after-race") == 2
    assert count(item.admin, "notification_deliveries") == 2


def test_database_rejects_app_content_and_receipt_inside_quiet_hours(native_contact):
    item = native_contact
    prepared = prepare(item)
    approve(item, prepared)
    set_clock(item.admin, at(item, 23, 0))
    with pytest.raises((CheckViolation, RaiseException)):
        item.admin.execute(
            "INSERT INTO notification_deliveries(id,tenant_id,run_id,channel,template_id,"
            "target_ref,idempotency_key,status,title,body) VALUES "
            "(%s,%s,%s,'app','manager_staff_contact:v1',%s,%s,'app_available','t','b')",
            (
                str(uuid4()),
                item.owner.tenant_id,
                prepared.run_id,
                item.recipients[0],
                "native:forced",
            ),
        )
    assert count(item.admin, "notification_deliveries") == 0


def test_window_ending_inside_quiet_hours_is_closed_as_expired_not_sent(native_contact):
    item = native_contact
    prepared = prepare(item)
    approve(item, prepared)
    set_clock(item.admin, at(item, 23, 0))
    ends = item.admin.execute(
        "SELECT execute_before FROM outbox WHERE job_type='aggregate_saga'"
    ).fetchone()["execute_before"]
    assert (
        item.saga.claim_next(item.scope, worker_id="native:expiry", now=ends + timedelta(seconds=1))
        is None
    )
    status = item.admin.execute("SELECT status FROM outbox").fetchone()["status"]
    assert status == "expired_unexecuted"
    assert {s["status"] for s in pending_steps(item)} == {"cancelled"}  # never started
    set_clock(item.admin, following(at(item, 23, 0), 8, 30))
    assert item.worker.dispatch(item.scope, worker_id="native:late") == 0
    assert count(item.admin, "notification_deliveries") == 0


def test_case_changed_after_approval_blocks_the_send_without_effect(native_contact):
    item = native_contact
    prepared = prepare(item)
    approve(item, prepared)
    bump_case(item)  # the reviewed Case state is no longer the current one
    set_clock(item.admin, at(item, 12, 0))
    assert item.worker.dispatch(item.scope, worker_id="native:drift") == 0
    assert count(item.admin, "notification_deliveries") == 0
    assert count(item.admin, "manager_staff_contact_receipts") == 0
    assert all(s["started_at"] is None for s in pending_steps(item))


@pytest.mark.parametrize("command", ["stop", "takeover"])
def test_human_stop_or_takeover_before_release_cancels_the_unsent_contact(native_contact, command):
    item = native_contact
    prepared = prepare(item)
    approve(item, prepared)
    set_clock(item.admin, at(item, 23, 0))
    assert item.worker.dispatch(item.scope, worker_id="native:held") == 0
    case = item.cases.load(item.case_id, item.scope, store_id=item.owner.store_id)
    PostgresManagerCaseControlCoordinator(item.app, cases=item.cases).control(
        case_id=item.case_id,
        store_id=item.owner.store_id,
        scope=item.scope,
        command=command,
        expected_version=case.version,
        event_id=str(uuid4()),
        idempotency_key=f"control-{command}",
        actor_ref=item.owner.actor_id,
        occurred_at=datetime.now(UTC),
        evidence_refs=("request:human-control",),
    )
    set_clock(item.admin, following(at(item, 23, 0), 9, 0))
    assert item.worker.dispatch(item.scope, worker_id="native:cancelled") == 0
    assert count(item.admin, "notification_deliveries") == 0
    assert count(item.admin, "manager_staff_contact_receipts") == 0
    assert item.admin.execute("SELECT status FROM outbox").fetchone()["status"] in {
        "cancelled",
        "dead_letter",
    }
    assert {s["status"] for s in pending_steps(item)} == {"cancelled"}
