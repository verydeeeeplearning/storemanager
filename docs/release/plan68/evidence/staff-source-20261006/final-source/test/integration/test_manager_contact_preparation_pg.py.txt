"""Real selected mgr01/F03 source to immutable APP inquiry preparation, no send."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation, InsufficientPrivilege
from psycopg.rows import dict_row
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.korea_time import KST
from src.domain.services.manager_contact_preview import (
    ContactChannel,
    ContactPurpose,
    ContactScope,
    ContactSender,
    ContactSenderKind,
    parse_manager_contact_approval_payload,
)
from src.infrastructure.api.schedules import (
    CreateScheduleCycleBody,
    PostgresScheduleService,
    PutAvailabilityBody,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_contact_source_transaction_pg import (
    _publish,
    _stop,
)
from test.integration.test_manager_contact_source_transaction_pg import (
    contact_source as contact_source,
)
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture
def inquiry(contact_source, request):
    source = contact_source
    admin = source.env["admin"]
    tenant, store = source.scope.tenant_id, source.scope.store_id
    owner = ProductIdentity(tenant, source.actor.principal_id, "owner", store)
    service = PostgresScheduleService(source.env["app"])
    recipients = tuple(sorted(str(uuid4()) for _ in range(2)))
    absent, shift, attendance, vacancy = (str(uuid4()) for _ in range(4))
    params = getattr(request, "param", {})
    hour = params.get("shift_hour", 8) if isinstance(params, dict) else 8
    start = (datetime.now(UTC) + timedelta(days=2)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )
    end = start + timedelta(hours=4)
    day = start.astimezone(KST).date()
    week = day - timedelta(days=day.weekday())
    cycle = service.create_cycle(
        owner,
        CreateScheduleCycleBody(
            store_id=store, week_start=week, timezone="Asia/Seoul", idempotency_key="contact:cycle"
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
        service.put_availability(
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
        "attendance_record_id,"
        "absence_evidence_ref,staff_id,shift_start_at,shift_end_at,payload_hash,"
        "idempotency_key,detected_by) "
        "VALUES (%s,%s,%s,%s,%s,'synthetic:absence',%s,%s,%s,%s,'contact:vacancy',%s)",
        (vacancy, tenant, store, shift, attendance, absent, start, end, "a" * 64, owner.actor_id),
    )
    now = datetime.now(UTC)
    contact = ContactScope(
        ContactPurpose.TRANSACTIONAL_INFORMATION,
        recipients,
        ContactChannel.APP,
        "가능한 시간을 직원 화면에서 응답해 주세요.",
        now - timedelta(seconds=1),
        now + timedelta(hours=1),
        1,
        1,
        ContactSender(ContactSenderKind.HUMAN, owner.actor_id),
        now + timedelta(seconds=request.param["followup_seconds"])
        if isinstance(getattr(request, "param", None), dict)
        else now + timedelta(minutes=30),
    )
    return SimpleNamespace(
        source=source,
        admin=admin,
        owner=owner,
        service=service,
        recipients=recipients,
        contact=contact,
        vacancy=vacancy,
        cycle=cycle.id,
    )


def repository(item):
    from src.infrastructure.persistence.manager_contact_preparations import (
        PostgresManagerContactPreparations,
    )

    return PostgresManagerContactPreparations(
        item.source.env["app"], decisions=item.source.repo, schedules=item.service
    )


def prepare(item, *, key="contact:prepare", contact=None):
    return repository(item).prepare(
        item.owner,
        case_id=item.source.case_id,
        vacancy_id=item.vacancy,
        contact=contact or item.contact,
        idempotency_key=key,
    )


def effect_counts(item):
    return {
        table: item.admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
        for table in ("approval_requests", "outbox", "notification_deliveries", "shifts")
    }


def test_real_source_creates_exact_immutable_public_preparation_without_effects(inquiry):
    item = inquiry
    before = effect_counts(item)
    case_before = item.admin.execute(
        "SELECT * FROM manager_cases WHERE case_id=%s", (item.source.case_id,)
    ).fetchone()
    result = prepare(item)
    row = item.admin.execute(
        "SELECT * FROM manager_vacancy_contact_preparations WHERE id=%s", (result["id"],)
    ).fetchone()
    public = parse_manager_contact_approval_payload(
        row["manager_contact_preview"], row["manager_contact_semantic_hash"]
    )
    assert public.contact == item.contact
    assert public.manager_binding.decision_id == item.source.existing[1].decision_id
    assert len(row["aggregate_steps"]) == 4
    assert row["aggregate_steps"][2]["not_before"] == item.contact.followup_at.isoformat()
    assert all(step["tool_name"] == "manager_vacancy_contact" for step in row["aggregate_steps"])
    assert effect_counts(item) == before
    assert (
        item.admin.execute(
            "SELECT * FROM manager_cases WHERE case_id=%s", (item.source.case_id,)
        ).fetchone()
        == case_before
    )
    assert (
        "selected_manager" not in row["manager_contact_preview"]
        and "decision" not in row["manager_contact_preview"]
    )


def test_exact_replay_after_repository_restart_keeps_one_preparation(inquiry):
    original = prepare(inquiry)
    assert prepare(inquiry) == original
    assert (
        inquiry.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_preparations"
        ).fetchone()["n"]
        == 1
    )


@pytest.mark.parametrize("change", ["message", "recipients", "time"])
def test_same_command_key_cannot_change_reviewed_binding(inquiry, change):
    prepare(inquiry)
    changes = {
        "message": {"message": "바뀐 문의입니다."},
        "recipients": {"recipient_ids": inquiry.recipients[:1]},
        "time": {"followup_at": inquiry.contact.followup_at + timedelta(minutes=1)},
    }
    with pytest.raises(ManagerContractConflict):
        prepare(inquiry, contact=replace(inquiry.contact, **changes[change]))


@pytest.mark.parametrize("writer", ["stop", "source", "revoked", "resigned"])
def test_current_source_and_authority_changes_block_new_preparation(inquiry, writer):
    if writer == "stop":
        assert _stop(inquiry.source).status_code == 200
    elif writer == "source":
        _publish(inquiry.source)
    elif writer == "revoked":
        inquiry.admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (inquiry.owner.actor_id,),
        )
    else:
        inquiry.admin.execute(
            "UPDATE staff SET employment_status='resigned' WHERE staff_id=%s",
            (inquiry.recipients[0],),
        )
    with pytest.raises((ManagerContractConflict, PermissionDenied, InvalidValue)):
        prepare(inquiry)
    assert (
        inquiry.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_preparations"
        ).fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize(
    "response", ["available", "partially_available", "unavailable", "withdrawal"]
)
def test_any_current_terminal_own_reply_excludes_fresh_inquiry(inquiry, response):
    from psycopg.types.json import Jsonb

    payload = {"response": response}
    inquiry.admin.execute(
        "INSERT INTO schedule_vacancy_artifacts(id,tenant_id,store_id,vacancy_id,artifact_kind,"
        "subject_staff_id,actor_id,actor_role,payload,payload_hash,risk_tier,"
        "approval_contract,idempotency_key) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,'staff',%s,%s,'R1','NONE',%s)",
        (
            str(uuid4()),
            inquiry.owner.tenant_id,
            inquiry.owner.store_id,
            inquiry.vacancy,
            "withdrawal" if response == "withdrawal" else "candidate_response",
            inquiry.recipients[0],
            inquiry.recipients[0],
            Jsonb(payload),
            "a" * 64,
            f"synthetic:reply:{response}",
        ),
    )
    # The synthetic prior reply is an input fixture; preparation still reads it through app RLS.
    with pytest.raises(ManagerContractConflict):
        prepare(inquiry)


def test_legacy_count_without_exact_public_followup_time_cannot_prepare(inquiry):
    with pytest.raises(InvalidValue):
        prepare(inquiry, contact=replace(inquiry.contact, followup_at=None))


def test_app_preparation_is_append_only_and_tenant_scoped(inquiry):
    created = prepare(inquiry)
    for sql in (
        "UPDATE manager_vacancy_contact_preparations SET idempotency_key='changed' WHERE id=%s",
        "DELETE FROM manager_vacancy_contact_preparations WHERE id=%s",
    ):
        with (
            inquiry.source.env["app"]() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            GucTenantScope(inquiry.owner.tenant_id).apply(conn)
            with pytest.raises((CheckViolation, InsufficientPrivilege)):
                cur.execute(sql, (created["id"],))
    with (
        inquiry.source.env["app"]() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        GucTenantScope(inquiry.source.env["seeds"]["tenant_b"]).apply(conn)
        cur.execute(
            "SELECT * FROM manager_vacancy_contact_preparations WHERE id=%s", (created["id"],)
        )
        assert cur.fetchone() is None


def clone_in_app(item, *, key, change):
    import json

    from psycopg.types.json import Jsonb

    original = dict(prepare(item))
    original.update(id=str(uuid4()), idempotency_key=key)
    change(original)
    with (
        item.source.env["app"]() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        GucTenantScope(item.owner.tenant_id).apply(conn)
        cur.execute(
            "INSERT INTO manager_vacancy_contact_preparations "
            "SELECT (jsonb_populate_record(NULL::manager_vacancy_contact_preparations,%s)).*",
            (Jsonb(original, dumps=lambda value: json.dumps(value, default=str)),),
        )


def test_app_cannot_copy_private_decision_metadata_into_public_preparation(inquiry):
    with pytest.raises(CheckViolation):
        clone_in_app(
            inquiry,
            key="private:forged",
            change=lambda row: row["manager_contact_preview"].update(
                selected_manager={"private_reason": "synthetic private"}
            ),
        )
    with pytest.raises(CheckViolation):
        clone_in_app(
            inquiry,
            key="private:decision",
            change=lambda row: row["manager_contact_preview"].update(
                decision={"private_reason": "synthetic private"}
            ),
        )


def test_persisted_forged_step_does_not_become_valid_by_replaying_its_request_key(inquiry):
    clone_in_app(
        inquiry,
        key="tampered:steps",
        change=lambda row: row["step_payloads"][0].update(
            message="This is outside the reviewed scope"
        ),
    )
    before = effect_counts(inquiry)
    with pytest.raises(ManagerContractConflict):
        prepare(inquiry, key="tampered:steps")
    assert effect_counts(inquiry) == before


def test_pending_employee_authority_write_blocks_new_preparation_without_stale_admission(
    inquiry, admin_conn_factory
):
    prepare(inquiry)
    before = effect_counts(inquiry)
    with admin_conn_factory() as writer:
        writer.execute(
            "UPDATE staff SET employment_status='resigned' WHERE tenant_id=%s AND staff_id=%s",
            (inquiry.owner.tenant_id, inquiry.recipients[0]),
        )
        with pytest.raises(ManagerContractConflict, match="authority changed"):
            prepare(inquiry, key="authority:pending")
        writer.rollback()
    assert effect_counts(inquiry) == before
    assert (
        inquiry.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_preparations"
        ).fetchone()["n"]
        == 1
    )


@pytest.mark.parametrize("writer_kind", ["staff_authority", "case_stop"])
def test_preparation_first_holds_current_source_and_recipient_authority_until_actual_commit(
    inquiry, monkeypatch, admin_conn_factory, writer_kind
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic, sleep

    from src.infrastructure.persistence.manager_contact_preparations import (
        PostgresManagerContactPreparations,
    )

    entered, release = Event(), Event()
    seen = {}
    original = PostgresManagerContactPreparations._current

    def hold_current(self, cur, *args, **kwargs):
        result = original(self, cur, *args, **kwargs)
        cur.execute("SELECT pg_backend_pid() AS pid")
        seen["reader_pid"] = cur.fetchone()["pid"]
        entered.set()
        assert release.wait(10)
        return result

    monkeypatch.setattr(PostgresManagerContactPreparations, "_current", hold_current)
    before = effect_counts(inquiry)

    def writer():
        if writer_kind == "case_stop":
            response = _stop(inquiry.source)
            assert response.status_code == 200, response.text
        else:
            with admin_conn_factory() as conn:
                conn.execute(
                    "UPDATE staff SET employment_status='resigned' "
                    "WHERE tenant_id=%s AND staff_id=%s",
                    (inquiry.owner.tenant_id, inquiry.recipients[0]),
                )
        return "committed"

    with ThreadPoolExecutor(max_workers=2) as pool:
        reader = pool.submit(prepare, inquiry)
        assert entered.wait(10)
        future = pool.submit(writer)
        try:
            deadline, blocked = monotonic() + 5, False
            while monotonic() < deadline:
                row = inquiry.admin.execute(
                    "SELECT EXISTS(SELECT 1 FROM pg_stat_activity "
                    "WHERE %s=ANY(pg_blocking_pids(pid))) AS blocked",
                    (seen["reader_pid"],),
                ).fetchone()
                if row["blocked"]:
                    blocked = True
                    break
                sleep(0.01)
            assert blocked, "the real competing write must wait for the preparation transaction"
            assert (
                inquiry.admin.execute(
                    "SELECT count(*) AS n FROM manager_vacancy_contact_preparations"
                ).fetchone()["n"]
                == 0
            )
        finally:
            release.set()
        preparation = reader.result(10)
        assert future.result(10) == "committed"
    assert inquiry.admin.execute(
        "SELECT id::text FROM manager_vacancy_contact_preparations"
    ).fetchone()["id"] == str(preparation["id"])
    assert effect_counts(inquiry) == before
    with pytest.raises((ManagerContractConflict, PermissionDenied)):
        prepare(inquiry, key="after:committed-authority-change")
