"""PLAN_40 F03 local schedule/vacancy proposal slice on PostgreSQL/RLS."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.value_objects.approval import canonical_payload_hash
from src.infrastructure.api.main import create_app
from src.infrastructure.api.schedules import (
    PostgresScheduleService,
    VacancyObjectionBody,
    VacancyResponseBody,
    VacancyWithdrawalBody,
)

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_WEEK = date(2026, 7, 13)
_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
# Approval execution deadlines are enforced by the DB clock (`clock_timestamp()` in
# approval_reader._decide) — a safety control that deliberately does not trust an
# app-supplied time, so it cannot be frozen with the injected _NOW.  A runtime approval
# deadline therefore has to sit in the future of *both* clocks: the frozen _NOW that
# stamps the preparation and the real clock that decides the approval.
_RUNTIME_DEADLINE = datetime.now(UTC) + timedelta(days=1)
_OWNER = "schedule-owner"
_MANAGER = "schedule-manager"
_STAFF = "schedule-staff"
_FORGED = "schedule-forged"
_STAFF_A = "staff-a"
_STAFF_B = "staff-b"
_STAFF_AFTER_SNAPSHOT = "staff-after-snapshot"
_RUNTIME_REQUESTER = "33333333-3333-4333-8333-333333333333"
_RUNTIME_REVIEWER = "44444444-4444-4444-8444-444444444444"
#: 🔒 같은 **테넌트 A** 의 두 번째 매장. `DB_STORE_B` 는 테넌트 B 라 RLS 가 먼저 막는다 —
#: 그리고 근무표 테이블에는 매장을 아는 RLS 정책이 **하나도 없다**(`pg_policies` 실조회).
_STORE_A2 = "aaaaaaaa-2222-4222-8222-222222222222"
#: 🔒 `DB_STORE_A`(`aaaaaaaa-1111…`)보다 **작은** id 를 가진 매장. 인덱스 순서를 뒤집어
#: "매장 절이 빠졌을 때 틀린 행이 잡힌다" 를 결정적으로 만드는 것이 이 매장의 유일한 일이다.
_STORE_A0 = "00000000-0000-4000-8000-0000000000a0"
_MANAGER_A2 = "schedule-manager-a2"


@pytest.fixture
def schedule_client(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A'),(%s,%s,'B')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for actor, role in (
        (_OWNER, "owner"),
        (_MANAGER, "store_manager"),
        (_STAFF, "staff"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A, role),
        )
    for staff_id in (_STAFF_A, _STAFF_B):
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,"
            "self_consent_ref,is_minor) VALUES (%s,%s,%s,%s,'employed','consent:test',false)",
            (str(uuid4()), DB_TENANT_A, staff_id, staff_id),
        )
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), DB_TENANT_A, staff_id, DB_STORE_A),
        )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        # 매장 전환기가 두 번째 매장을 고른 **같은** 점주 · 그 매장에만 소속된 점장.
        "owner-a2": ProductIdentity(DB_TENANT_A, _OWNER, "owner", _STORE_A2),
        "manager-a2": ProductIdentity(DB_TENANT_A, _MANAGER_A2, "store_manager", _STORE_A2),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "staff-a": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_A),
        "staff-b": ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_A),
        "staff-after-snapshot": ProductIdentity(
            DB_TENANT_A, _STAFF_AFTER_SNAPSHOT, "staff", DB_STORE_A
        ),
        "staff-b-cross-store": ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_B),
        "staff-b-cross-tenant": ProductIdentity(DB_TENANT_B, _STAFF_B, "staff", DB_STORE_B),
        "forged": ProductIdentity(DB_TENANT_A, _FORGED, "store_manager", DB_STORE_A),
    }
    service = PostgresScheduleService(app_conn_factory, clock=lambda: _NOW)
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            schedule_service=service,
        )
    )
    return client, pg_admin


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_cycle(
    client: TestClient,
    *,
    store_id: str = DB_STORE_A,
    token: str = "manager",
    idempotency_key: str = "cycle:2026-07-13",
) -> str:
    response = client.post(
        "/v1/schedules/cycles",
        headers=_auth(token),
        json={
            "store_id": store_id,
            "week_start": _WEEK.isoformat(),
            "timezone": "Asia/Seoul",
            "idempotency_key": idempotency_key,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _draft_payload(expected_version: int, *, key: str, start_hour: int = 0):
    return {
        "expected_version": expected_version,
        "assignments": [
            {
                "assignment_id": "assignment-a",
                "staff_id": _STAFF_A,
                "start_at": datetime(2026, 7, 13, start_hour, tzinfo=UTC).isoformat(),
                "end_at": datetime(2026, 7, 13, start_hour + 8, tzinfo=UTC).isoformat(),
                "break_minutes": 60,
                "availability_basis": "missing",
            }
        ],
        "uncovered_slots": [],
        "soft_tradeoffs": ["manual demand source"],
        "ruleset_version": "labor-rules:test-v1",
        "idempotency_key": key,
    }


def _own_reply_vacancy(schedule_client):
    """Existing immutable authority rows for U08; this fixture does not test detection."""
    client, admin = schedule_client
    cycle_id = _create_cycle(client)
    start, end = datetime(2026, 7, 15, 0, tzinfo=UTC), datetime(2026, 7, 15, 8, tzinfo=UTC)
    availability = client.put(
        f"/v1/schedules/cycles/{cycle_id}/availability/me",
        headers=_auth("staff-b"),
        json={
            "expected_version": 0,
            "available_windows": [{"start_at": start.isoformat(), "end_at": end.isoformat()}],
            "idempotency_key": "u08:availability:1",
        },
    )
    assert availability.status_code == 200, availability.text
    shift, attendance, vacancy = str(uuid4()), str(uuid4()), str(uuid4())
    admin.execute(
        "INSERT INTO shifts(id,tenant_id,store_id,staff_id,start_at,end_at,break_minutes,status) "
        "VALUES (%s,%s,%s,%s,%s,%s,60,'committed')",
        (shift, DB_TENANT_A, DB_STORE_A, _STAFF_A, start, end),
    )
    admin.execute(
        "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,%s,%s,'confirmed_absence')",
        (attendance, DB_TENANT_A, DB_STORE_A, date(2026, 7, 15), _STAFF_A),
    )
    admin.execute(
        "INSERT INTO schedule_vacancies(id,tenant_id,store_id,affected_shift_id,"
        "attendance_record_id,absence_evidence_ref,staff_id,shift_start_at,shift_end_at,"
        "payload_hash,idempotency_key,detected_by,detected_at) "
        "VALUES (%s,%s,%s,%s,%s,'evidence:u08-absence',%s,%s,%s,%s,%s,%s,%s)",
        (
            vacancy,
            DB_TENANT_A,
            DB_STORE_A,
            shift,
            attendance,
            _STAFF_A,
            start,
            end,
            "a" * 64,
            f"u08:vacancy:{vacancy}",
            _MANAGER,
            _NOW,
        ),
    )
    payload = {"candidates": [{"staff_id": _STAFF_B, "eligible": True}]}
    admin.execute(
        "INSERT INTO schedule_vacancy_artifacts(id,tenant_id,store_id,vacancy_id,"
        "artifact_kind,actor_id,actor_role,payload,payload_hash,risk_tier,approval_contract,"
        "idempotency_key) VALUES (%s,%s,%s,%s,'candidate_snapshot',%s,'store_manager',"
        "%s,%s,'R1','NONE',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            vacancy,
            _MANAGER,
            Jsonb(payload),
            canonical_payload_hash(payload),
            f"u08:snapshot:{vacancy}",
        ),
    )
    return vacancy, cycle_id


@pytest.mark.security
@pytest.mark.parametrize("response", ["available", "unavailable", "question"])
def test_u08_affected_staff_cannot_submit_a_candidate_response(schedule_client, response):
    client, admin = schedule_client
    vacancy, _ = _own_reply_vacancy(schedule_client)
    own = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-a"))
    assert own.status_code == 200
    assert "submit_response" not in own.json()["available_actions"]
    result = client.post(
        f"/v1/vacancies/{vacancy}/responses/me",
        headers=_auth("staff-a"),
        json={"response": response, "idempotency_key": f"u08:affected:{response}"},
    )
    assert result.status_code == 403, result.text
    assert (
        admin.execute(
            "SELECT count(*) AS n FROM schedule_vacancy_artifacts "
            "WHERE vacancy_id=%s AND artifact_kind='candidate_response'",
            (vacancy,),
        ).fetchone()["n"]
        == 0
    )


@pytest.mark.security
@pytest.mark.parametrize(
    "operation,command",
    [
        ("responses", {"response": "unavailable"}),
        ("responses", {"response": "question"}),
        ("withdrawals", {"reason": "withdraw"}),
        ("objections", {"reason": "review"}),
    ],
)
def test_u08_unrelated_current_member_cannot_mutate_a_hidden_request(
    schedule_client, operation, command
):
    client, admin = schedule_client
    vacancy, _ = _own_reply_vacancy(schedule_client)
    admin.execute(
        "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,self_consent_ref,is_minor) "
        "VALUES (%s,%s,%s,'late member','employed','consent:u08',false)",
        (str(uuid4()), DB_TENANT_A, _STAFF_AFTER_SNAPSHOT),
    )
    admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'staff','active')",
        (str(uuid4()), DB_TENANT_A, _STAFF_AFTER_SNAPSHOT, DB_STORE_A),
    )
    assert (
        client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-after-snapshot")).status_code
        == 403
    )
    result = client.post(
        f"/v1/vacancies/{vacancy}/{operation}/me",
        headers=_auth("staff-after-snapshot"),
        json={**command, "idempotency_key": f"u08:unrelated:{operation}"},
    )
    assert result.status_code == 403, result.text
    assert (
        admin.execute(
            "SELECT count(*) AS n FROM schedule_vacancy_artifacts "
            "WHERE vacancy_id=%s AND subject_staff_id=%s",
            (vacancy, _STAFF_AFTER_SNAPSHOT),
        ).fetchone()["n"]
        == 0
    )
    assert admin.execute("SELECT count(*) AS n FROM manager_cases").fetchone()["n"] == 0


@pytest.mark.parametrize("response", ["available", "unavailable", "question"])
def test_u08_same_human_command_replays_after_current_source_inputs_change(
    schedule_client, response
):
    client, admin = schedule_client
    vacancy, cycle = _own_reply_vacancy(schedule_client)
    command = {"response": response, "idempotency_key": "u08:stable-command"}
    first = client.post(
        f"/v1/vacancies/{vacancy}/responses/me", headers=_auth("staff-b"), json=command
    )
    assert first.status_code == 201, first.text
    changed = client.put(
        f"/v1/schedules/cycles/{cycle}/availability/me",
        headers=_auth("staff-b"),
        json={
            "expected_version": 1,
            "available_windows": [],
            "idempotency_key": "u08:availability:2",
        },
    )
    assert changed.status_code == 200, changed.text
    replay = client.post(
        f"/v1/vacancies/{vacancy}/responses/me", headers=_auth("staff-b"), json=command
    )
    assert replay.status_code == 201, replay.text
    assert replay.json() == first.json()
    changed_command = client.post(
        f"/v1/vacancies/{vacancy}/responses/me",
        headers=_auth("staff-b"),
        json={**command, "note": "changed intent"},
    )
    assert changed_command.status_code == 422
    fresh_available = client.post(
        f"/v1/vacancies/{vacancy}/responses/me",
        headers=_auth("staff-b"),
        json={"response": "available", "idempotency_key": "u08:new-command"},
    )
    assert fresh_available.status_code == 422
    assert (
        admin.execute(
            "SELECT count(*) AS n FROM schedule_vacancy_artifacts "
            "WHERE vacancy_id=%s AND artifact_kind='candidate_response'",
            (vacancy,),
        ).fetchone()["n"]
        == 1
    )


@pytest.mark.security
def test_u08_saved_command_replay_still_requires_current_employee_membership(schedule_client):
    client, admin = schedule_client
    vacancy, _ = _own_reply_vacancy(schedule_client)
    command = {"response": "unavailable", "idempotency_key": "u08:revoked-replay"}
    assert (
        client.post(
            f"/v1/vacancies/{vacancy}/responses/me", headers=_auth("staff-b"), json=command
        ).status_code
        == 201
    )
    admin.execute(
        "UPDATE tenant_memberships SET status='revoked' "
        "WHERE tenant_id=%s AND store_id=%s AND user_id=%s",
        (DB_TENANT_A, DB_STORE_A, _STAFF_B),
    )
    assert (
        client.post(
            f"/v1/vacancies/{vacancy}/responses/me", headers=_auth("staff-b"), json=command
        ).status_code
        == 403
    )


@pytest.mark.security
@pytest.mark.parametrize(
    "token,status", [("staff-b-cross-store", 403), ("staff-b-cross-tenant", 422)]
)
def test_u08_direct_response_preserves_current_tenant_and_store_scope(
    schedule_client, token, status
):
    client, admin = schedule_client
    vacancy, _ = _own_reply_vacancy(schedule_client)
    result = client.post(
        f"/v1/vacancies/{vacancy}/responses/me",
        headers=_auth(token),
        json={"response": "unavailable", "idempotency_key": "u08:foreign-scope"},
    )
    assert result.status_code == status, result.text
    assert (
        admin.execute(
            "SELECT count(*) AS n FROM schedule_vacancy_artifacts "
            "WHERE artifact_kind='candidate_response'"
        ).fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize(
    "operation,command",
    [
        ("withdrawals", {"reason": "withdraw"}),
        ("objections", {"reason": "review", "evidence_refs": ["schedule:own"]}),
    ],
)
def test_u08_exact_self_command_replay_does_not_repeat_case_changes(
    schedule_client, operation, command
):
    client, admin = schedule_client
    vacancy, _ = _own_reply_vacancy(schedule_client)
    assert (
        client.post(
            f"/v1/vacancies/{vacancy}/responses/me",
            headers=_auth("staff-b"),
            json={"response": "available", "idempotency_key": "u08:before-command"},
        ).status_code
        == 201
    )
    body = {**command, "idempotency_key": f"u08:command:{operation}"}
    first = client.post(
        f"/v1/vacancies/{vacancy}/{operation}/me", headers=_auth("staff-b"), json=body
    )
    assert first.status_code == 201, first.text
    before_cases = admin.execute(
        "SELECT case_id,version,lifecycle FROM manager_cases ORDER BY case_id"
    ).fetchall()
    before_events = admin.execute(
        "SELECT event_id FROM manager_case_events ORDER BY event_id"
    ).fetchall()
    replay = client.post(
        f"/v1/vacancies/{vacancy}/{operation}/me", headers=_auth("staff-b"), json=body
    )
    assert replay.status_code == 201, replay.text
    assert replay.json() == first.json()
    assert (
        admin.execute(
            "SELECT case_id,version,lifecycle FROM manager_cases ORDER BY case_id"
        ).fetchall()
        == before_cases
    )
    assert (
        admin.execute("SELECT event_id FROM manager_case_events ORDER BY event_id").fetchall()
        == before_events
    )
    assert admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


def test_u08_same_key_parallel_commands_have_one_immutable_receipt(
    schedule_client, app_conn_factory
):
    _, admin = schedule_client
    vacancy, _ = _own_reply_vacancy(schedule_client)
    identity = ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_A)
    service = PostgresScheduleService(app_conn_factory, clock=lambda: _NOW)
    barrier = Barrier(2)

    def submit():
        barrier.wait(timeout=5)
        return service.submit_vacancy_response(
            identity,
            vacancy_id=vacancy,
            body=VacancyResponseBody(response="unavailable", idempotency_key="u08:parallel"),
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(submit) for _ in range(2)]
        artifacts = [future.result(timeout=10) for future in futures]
    assert artifacts[0] == artifacts[1]
    assert (
        admin.execute(
            "SELECT count(*) AS n FROM schedule_vacancy_artifacts "
            "WHERE tenant_id=%s AND idempotency_key='u08:parallel'",
            (DB_TENANT_A,),
        ).fetchone()["n"]
        == 1
    )
    assert admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


@pytest.mark.parametrize(
    "operation,lifecycle", [("withdrawal", "assessing"), ("objection", "needs_takeover")]
)
def test_u08_case_write_failure_rolls_back_source_and_case_before_same_key_retry(
    schedule_client, app_conn_factory, monkeypatch, operation, lifecycle
):
    """Fault after actual Case/event SQL must roll back the caller's artifact too."""
    client, admin = schedule_client
    vacancy, _ = _own_reply_vacancy(schedule_client)
    available = client.post(
        f"/v1/vacancies/{vacancy}/responses/me",
        headers=_auth("staff-b"),
        json={"response": "available", "idempotency_key": "u08:atomic:available"},
    )
    assert available.status_code == 201, available.text
    identity = ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_A)
    service = PostgresScheduleService(app_conn_factory, clock=lambda: _NOW)
    if operation == "withdrawal":
        command, body = (
            service.withdraw_vacancy_response,
            VacancyWithdrawalBody(reason="withdraw", idempotency_key="u08:atomic:retry"),
        )
    else:
        command, body = (
            service.create_vacancy_objection,
            VacancyObjectionBody(
                reason="review", evidence_refs=("schedule:own",), idempotency_key="u08:atomic:retry"
            ),
        )

    def snapshot():
        return (
            admin.execute(
                "SELECT id,payload_hash FROM schedule_vacancy_artifacts "
                "WHERE vacancy_id=%s ORDER BY id",
                (vacancy,),
            ).fetchall(),
            admin.execute(
                "SELECT case_id,version,lifecycle FROM manager_cases ORDER BY case_id"
            ).fetchall(),
            admin.execute("SELECT event_id FROM manager_case_events ORDER BY event_id").fetchall(),
        )

    before = snapshot()
    actual_transition = service._case_projector.transition_in_transaction

    def fail_after_case_write(*args, **kwargs):
        case = actual_transition(*args, **kwargs)
        assert case.lifecycle.value == lifecycle
        raise RuntimeError("fault after actual Case SQL")

    with monkeypatch.context() as patch:
        patch.setattr(service._case_projector, "transition_in_transaction", fail_after_case_write)
        with pytest.raises(RuntimeError, match="fault after actual Case SQL"):
            command(identity, vacancy_id=vacancy, body=body)
    assert snapshot() == before

    receipt = command(identity, vacancy_id=vacancy, body=body)
    committed = snapshot()
    assert len(committed[0]) == len(before[0]) + 1
    assert len(committed[1]) == len(before[1]) + 1
    assert len(committed[2]) == len(before[2]) + (2 if operation == "withdrawal" else 3)
    case = admin.execute(
        "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
        (DB_TENANT_A, f"schedule-vacancy:{vacancy}"),
    ).fetchone()
    assert case["lifecycle"] == lifecycle
    assert command(identity, vacancy_id=vacancy, body=body) == receipt
    assert snapshot() == committed
    assert admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


@pytest.mark.parametrize(
    "operation,lifecycle", [("withdrawal", "assessing"), ("objection", "needs_takeover")]
)
def test_u08_parallel_self_commands_keep_one_receipt_and_one_case_transition_path(
    schedule_client, app_conn_factory, operation, lifecycle
):
    client, admin = schedule_client
    vacancy, _ = _own_reply_vacancy(schedule_client)
    available = client.post(
        f"/v1/vacancies/{vacancy}/responses/me",
        headers=_auth("staff-b"),
        json={"response": "available", "idempotency_key": "u08:atomic-parallel:available"},
    )
    assert available.status_code == 201, available.text
    identity = ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_A)
    service = PostgresScheduleService(app_conn_factory, clock=lambda: _NOW)
    barrier = Barrier(2)
    if operation == "withdrawal":
        command, body = (
            service.withdraw_vacancy_response,
            VacancyWithdrawalBody(reason="withdraw", idempotency_key="u08:atomic-parallel"),
        )
    else:
        command, body = (
            service.create_vacancy_objection,
            VacancyObjectionBody(
                reason="review",
                evidence_refs=("schedule:own",),
                idempotency_key="u08:atomic-parallel",
            ),
        )

    def submit():
        barrier.wait(timeout=5)
        return command(identity, vacancy_id=vacancy, body=body)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(submit) for _ in range(2)]
        receipts = [future.result(timeout=10) for future in futures]
    assert receipts[0] == receipts[1]
    assert (
        admin.execute(
            "SELECT count(*) AS n FROM schedule_vacancy_artifacts "
            "WHERE tenant_id=%s AND idempotency_key='u08:atomic-parallel'",
            (DB_TENANT_A,),
        ).fetchone()["n"]
        == 1
    )
    cases = admin.execute(
        "SELECT case_id,version,lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
        (DB_TENANT_A, f"schedule-vacancy:{vacancy}"),
    ).fetchall()
    assert len(cases) == 1
    assert cases[0]["lifecycle"] == lifecycle
    expected_events = 2 if operation == "withdrawal" else 3
    assert cases[0]["version"] == expected_events
    assert (
        admin.execute(
            "SELECT count(*) AS n FROM manager_case_events WHERE tenant_id=%s AND case_id=%s",
            (DB_TENANT_A, cases[0]["case_id"]),
        ).fetchone()["n"]
        == expected_events
    )
    assert admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0


def test_schedule_cycle_and_draft_are_immutable_proposals_with_exact_diff(schedule_client):
    client, admin = schedule_client
    cycle_id = _create_cycle(client)

    first = client.post(
        f"/v1/schedules/cycles/{cycle_id}/drafts",
        headers=_auth("manager"),
        json=_draft_payload(0, key="draft:1"),
    )

    assert first.status_code == 201
    draft = first.json()
    assert draft["version"] == 1
    assert draft["effect_capability"] == "PROPOSAL_ONLY"
    assert draft["approval_contract"] == "A1"
    assert draft["execution_status"] == "approval_required"
    assert draft["approval_ready"] is False
    assert draft["blocking_inputs"] == ["staff_availability"]
    assert draft["external_effect_count"] == 0

    second_payload = _draft_payload(1, key="draft:2", start_hour=1)
    second = client.post(
        f"/v1/schedules/cycles/{cycle_id}/drafts",
        headers=_auth("manager"),
        json=second_payload,
    )
    assert second.status_code == 201
    assert second.json()["diff"]["changed"][0]["assignment_id"] == "assignment-a"

    stale = client.post(
        f"/v1/schedules/cycles/{cycle_id}/drafts",
        headers=_auth("manager"),
        json=_draft_payload(1, key="draft:stale", start_hour=2),
    )
    assert stale.status_code == 409

    listing = client.get(
        "/v1/schedules",
        headers=_auth("owner"),
        params={
            "store_id": DB_STORE_A,
            "date_from": _WEEK.isoformat(),
            "date_to": "2026-07-19",
        },
    )
    assert listing.status_code == 200
    envelope = listing.json()
    assert envelope["primary_capability_id"] == "peo01"
    assert envelope["effect_capability"] == "PROPOSAL_ONLY"
    assert envelope["data"]["current_drafts"][0]["version"] == 2
    assert envelope["data"]["static_prototype"] is False
    assert admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"] == 0


def test_employee_availability_invalidates_old_draft_and_prepares_exact_fail_closed_saga(
    schedule_client,
):
    client, admin = schedule_client
    cycle_id = _create_cycle(client)
    availability = client.put(
        f"/v1/schedules/cycles/{cycle_id}/availability/me",
        headers=_auth("staff-a"),
        json={
            "expected_version": 0,
            "available_windows": [
                {
                    "start_at": datetime(2026, 7, 13, 0, tzinfo=UTC).isoformat(),
                    "end_at": datetime(2026, 7, 13, 8, tzinfo=UTC).isoformat(),
                }
            ],
            "idempotency_key": "availability:staff-a:1",
        },
    )
    assert availability.status_code == 200
    assert availability.json()["staff_id"] == _STAFF_A
    assert availability.json()["source"] == "employee_self"

    first = client.post(
        f"/v1/schedules/cycles/{cycle_id}/drafts",
        headers=_auth("manager"),
        json=_draft_payload(0, key="draft:availability:1"),
    )
    assert first.status_code == 201
    draft = first.json()
    assert draft["approval_ready"] is True
    assert draft["assignments"][0]["availability_basis"] == "employee_submission"
    assert draft["input_stale"] is False

    prepared = client.post(
        f"/v1/schedules/drafts/{draft['id']}/approval-request",
        headers=_auth("manager"),
        json={
            "channel": "app",
            "expected_cost_per_recipient_krw": 0,
            "execute_before": datetime(2026, 7, 15, 14, tzinfo=UTC).isoformat(),
            "idempotency_key": "schedule-approval:1",
        },
    )
    assert prepared.status_code == 201
    plan = prepared.json()
    assert plan["runtime_linkage_status"] == "unavailable"
    assert plan["usable"] is True
    assert plan["recipient_ids"] == [_STAFF_A]
    assert plan["aggregate_steps"][0]["tool_name"] == "schedule_shift_version_commit"
    assert plan["aggregate_steps"][1]["tool_name"] == "schedule_staff_notify"
    assert {step["risk_tier"] for step in plan["aggregate_steps"]} == {"R3"}
    deadline = datetime.fromisoformat(plan["execute_before"].replace("Z", "+00:00"))
    assert all(
        datetime.fromisoformat(step["execute_before"]).astimezone(UTC) == deadline.astimezone(UTC)
        for step in plan["aggregate_steps"]
    )
    assert admin.execute("SELECT count(*) AS count FROM approval_requests").fetchone()["count"] == 0
    assert admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"] == 0

    changed = client.put(
        f"/v1/schedules/cycles/{cycle_id}/availability/me",
        headers=_auth("staff-a"),
        json={
            "expected_version": 1,
            "unavailable_windows": [
                {
                    "start_at": datetime(2026, 7, 13, 0, tzinfo=UTC).isoformat(),
                    "end_at": datetime(2026, 7, 13, 8, tzinfo=UTC).isoformat(),
                }
            ],
            "idempotency_key": "availability:staff-a:2",
        },
    )
    assert changed.status_code == 200
    detail = client.get(f"/v1/schedules/cycles/{cycle_id}", headers=_auth("manager"))
    assert detail.status_code == 200
    old_version = next(v for v in detail.json()["data"]["versions"] if v["id"] == draft["id"])
    assert old_version["input_stale"] is True
    replayed_old = client.post(
        f"/v1/schedules/drafts/{draft['id']}/approval-request",
        headers=_auth("manager"),
        json={
            "channel": "app",
            "expected_cost_per_recipient_krw": 0,
            "execute_before": datetime(2026, 7, 15, 14, tzinfo=UTC).isoformat(),
            "idempotency_key": "schedule-approval:1",
        },
    )
    assert replayed_old.status_code == 201
    assert replayed_old.json()["usable"] is False
    assert replayed_old.json()["approval_executable"] is False
    assert replayed_old.json()["approval_request_id"] is None
    assert replayed_old.json()["outbox_id"] is None
    stale = client.post(
        f"/v1/schedules/drafts/{draft['id']}/approval-request",
        headers=_auth("manager"),
        json={
            "channel": "app",
            "execute_before": datetime(2026, 7, 15, 15, tzinfo=UTC).isoformat(),
            "idempotency_key": "schedule-approval:stale",
        },
    )
    assert stale.status_code == 409


# PLAN_44 Phase 3: `test_schedule_approval_runs_shared_graph_and_exact_local_saga`는
# capability 그래프 전체를 조립해 tick→승인→saga 실경로를 검증했다. 그래프가 제거돼
# 여기서는 검증할 수 없으므로 PLAN_45 도너 인수 요구(A10)로 이관했다.


def test_vacancy_detection_uses_only_confirmed_absence_and_never_contacts(schedule_client):
    client, admin = schedule_client
    cycle_id = _create_cycle(client)
    availability = client.put(
        f"/v1/schedules/cycles/{cycle_id}/availability/me",
        headers=_auth("staff-b"),
        json={
            "expected_version": 0,
            "available_windows": [
                {
                    "start_at": datetime(2026, 7, 13, 0, tzinfo=UTC).isoformat(),
                    "end_at": datetime(2026, 7, 13, 8, tzinfo=UTC).isoformat(),
                }
            ],
            "idempotency_key": "vacancy-availability:staff-b:1",
        },
    )
    assert availability.status_code == 200
    absent_shift = str(uuid4())
    neutral_shift = str(uuid4())
    absent_attendance = str(uuid4())
    neutral_attendance = str(uuid4())
    correction_id = str(uuid4())
    requested_event_id = str(uuid4())
    approved_event_id = str(uuid4())
    for shift_id, staff_id, day in (
        (absent_shift, _STAFF_A, 13),
        (neutral_shift, _STAFF_B, 14),
    ):
        admin.execute(
            "INSERT INTO shifts(id,tenant_id,store_id,staff_id,start_at,end_at,"
            "break_minutes,status) VALUES (%s,%s,%s,%s,%s,%s,60,'committed')",
            (
                shift_id,
                DB_TENANT_A,
                DB_STORE_A,
                staff_id,
                datetime(2026, 7, day, 0, tzinfo=UTC),
                datetime(2026, 7, day, 8, tzinfo=UTC),
            ),
        )
    admin.execute(
        "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,%s,%s,'record_missing'),"
        "(%s,%s,%s,%s,%s,'record_missing')",
        (
            absent_attendance,
            DB_TENANT_A,
            DB_STORE_A,
            date(2026, 7, 13),
            _STAFF_A,
            neutral_attendance,
            DB_TENANT_A,
            DB_STORE_A,
            date(2026, 7, 14),
            _STAFF_B,
        ),
    )
    admin.execute(
        "INSERT INTO attendance_corrections("
        "id,tenant_id,store_id,staff_id,original_attendance_id,proposed_change,reason,"
        "preview_hash,idempotency_key,requested_by,requested_role) "
        "VALUES (%s,%s,%s,%s,%s,%s,'employee confirmed absence',%s,%s,%s,'staff')",
        (
            correction_id,
            DB_TENANT_A,
            DB_STORE_A,
            _STAFF_A,
            absent_attendance,
            Jsonb({"status": "confirmed_absence"}),
            "a" * 64,
            "absence-correction:1",
            _STAFF_A,
        ),
    )
    admin.execute(
        "INSERT INTO attendance_correction_events("
        "id,tenant_id,store_id,correction_id,sequence,event_type,resulting_state,"
        "actor_id,actor_role,reason) VALUES "
        "(%s,%s,%s,%s,1,'requested','pending',%s,'staff','request')",
        (
            requested_event_id,
            DB_TENANT_A,
            DB_STORE_A,
            correction_id,
            _STAFF_A,
        ),
    )
    admin.execute(
        "INSERT INTO attendance_correction_events("
        "id,tenant_id,store_id,correction_id,sequence,event_type,resulting_state,"
        "actor_id,actor_role,reason,decision_ref,supersedes_event_id) VALUES "
        "(%s,%s,%s,%s,2,'approved','approved',%s,'store_manager','review',%s,%s)",
        (
            approved_event_id,
            DB_TENANT_A,
            DB_STORE_A,
            correction_id,
            _MANAGER,
            f"a2:{'b' * 64}",
            requested_event_id,
        ),
    )

    response = client.post(
        "/v1/vacancies/detect",
        headers=_auth("manager"),
        json={
            "store_id": DB_STORE_A,
            "date_from": _WEEK.isoformat(),
            "date_to": "2026-07-19",
            "timezone": "Asia/Seoul",
        },
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data["items"]) == 1
    assert data["items"][0]["attendance_record_id"] == absent_attendance
    assert data["items"][0]["absence_evidence_ref"].endswith(approved_event_id)
    assert data["items"][0]["candidate_order"] == [_STAFF_B]
    assert data["items"][0]["contact_state"] == "not_prepared"
    assert data["neutral_record_missing_ignored"] == 1
    assert response.json()["contributing_capability_refs"] == ["peo02"]
    assert admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"] == 0

    vacancy_id = data["items"][0]["id"]
    affected_self = client.get(f"/v1/vacancies/{vacancy_id}/me", headers=_auth("staff-a"))
    candidate_self = client.get(f"/v1/vacancies/{vacancy_id}/me", headers=_auth("staff-b"))
    assert affected_self.status_code == candidate_self.status_code == 200
    assert "affected_staff" in affected_self.json()["data"]["relations"]
    candidate_data = candidate_self.json()["data"]
    assert candidate_data["relations"] == ["candidate"]
    assert candidate_data["candidate_eligible"] is True
    assert candidate_data["available_response_options"] == [
        "available",
        "partially_available",
        "unavailable",
        "question",
    ]
    assert candidate_self.json()["available_actions"] == [
        "submit_response",
        "submit_objection",
    ]
    assert {
        "attendance_record_id",
        "absence_evidence_ref",
        "staff_id",
        "candidate_order",
        "candidate_snapshot",
        "responses",
        "fairness_reviews",
        "payload",
    }.isdisjoint(candidate_data)

    admin.execute(
        "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,"
        "self_consent_ref,is_minor) VALUES (%s,%s,%s,%s,'employed','consent:test',false)",
        (
            str(uuid4()),
            DB_TENANT_A,
            _STAFF_AFTER_SNAPSHOT,
            _STAFF_AFTER_SNAPSHOT,
        ),
    )
    admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'staff','active')",
        (
            str(uuid4()),
            DB_TENANT_A,
            _STAFF_AFTER_SNAPSHOT,
            DB_STORE_A,
        ),
    )
    assert (
        client.get(
            f"/v1/vacancies/{vacancy_id}/me",
            headers=_auth("staff-after-snapshot"),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/v1/vacancies/{vacancy_id}/me",
            headers=_auth("staff-b-cross-store"),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/v1/vacancies/{vacancy_id}/me",
            headers=_auth("staff-b-cross-tenant"),
        ).status_code
        == 422
    )
    assert client.get(f"/v1/vacancies/{vacancy_id}", headers=_auth("staff-b")).status_code == 403
    manager_case = admin.execute(
        "SELECT feature_id,lifecycle,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
        (DB_TENANT_A, f"schedule-vacancy:{vacancy_id}"),
    ).fetchone()
    assert manager_case is not None
    assert manager_case["feature_id"] == "F03"
    assert manager_case["lifecycle"] == "detected"
    assert manager_case["approval_refs"] == []
    assert manager_case["outbox_refs"] == []
    assert manager_case["receipt_refs"] == []
    preview = client.post(
        f"/v1/vacancies/{vacancy_id}/approval-previews",
        headers=_auth("manager"),
        json={
            "candidate_ids": [_STAFF_B],
            "channel": "app",
            "execute_before": datetime(2026, 7, 15, 14, tzinfo=UTC).isoformat(),
            "idempotency_key": "vacancy-preview:1",
        },
    )
    assert preview.status_code == 201
    assert preview.json()["approval_contract"] == "A1"
    assert preview.json()["risk_tier"] == "R3"
    assert preview.json()["external_effect_count"] == 0

    accepted = client.post(
        f"/v1/vacancies/{vacancy_id}/responses/me",
        headers=_auth("staff-b"),
        json={"response": "available", "idempotency_key": "vacancy-response:1"},
    )
    assert accepted.status_code == 201
    assert accepted.json()["payload"]["constraint_revalidation"]["status"] == "passed"
    accepted_self = client.get(f"/v1/vacancies/{vacancy_id}/me", headers=_auth("staff-b"))
    assert accepted_self.json()["data"]["response_state"] == "available"
    assert "withdraw_response" in accepted_self.json()["available_actions"]
    selected = client.post(
        f"/v1/vacancies/{vacancy_id}/selection-proposals",
        headers=_auth("manager"),
        json={"candidate_id": _STAFF_B, "idempotency_key": "vacancy-selection:1"},
    )
    assert selected.status_code == 201
    assert (
        admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
            (DB_TENANT_A, f"schedule-vacancy:{vacancy_id}"),
        ).fetchone()["lifecycle"]
        == "assessing"
    )
    withdrawn = client.post(
        f"/v1/vacancies/{vacancy_id}/withdrawals/me",
        headers=_auth("staff-b"),
        json={"reason": "schedule changed", "idempotency_key": "vacancy-withdraw:1"},
    )
    assert withdrawn.status_code == 201
    assert withdrawn.json()["payload"]["vacancy_reopened"] is True
    objection = client.post(
        f"/v1/vacancies/{vacancy_id}/objections/me",
        headers=_auth("staff-b"),
        json={"reason": "burden review", "idempotency_key": "vacancy-objection:1"},
    )
    assert objection.status_code == 201
    review = client.post(
        f"/v1/vacancies/{vacancy_id}/fairness-reviews",
        headers=_auth("manager"),
        json={
            "objection_id": objection.json()["id"],
            "outcome": "adjustment_required",
            "reason": "withdrawn candidate removed",
            "idempotency_key": "vacancy-review:1",
        },
    )
    assert review.status_code == 201
    completed_self = client.get(f"/v1/vacancies/{vacancy_id}/me", headers=_auth("staff-b"))
    assert completed_self.json()["data"]["response_state"] == "withdrawn"
    assert completed_self.json()["data"]["objection_state"] == "reviewed"
    assert (
        admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
            (DB_TENANT_A, f"schedule-vacancy:{vacancy_id}"),
        ).fetchone()["lifecycle"]
        == "needs_takeover"
    )
    detail = client.get(f"/v1/vacancies/{vacancy_id}", headers=_auth("manager"))
    assert detail.status_code == 200
    assert detail.json()["data"]["coordination_state"] == "reopened"
    assert (
        detail.json()["data"]["candidate_snapshot"]["fairness_audit"]["response_penalty_applied"]
        is False
    )
    assert (
        admin.execute("SELECT count(*) AS count FROM notification_deliveries").fetchone()["count"]
        == 0
    )
    assert admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"] == 0

    replay = client.post(
        "/v1/vacancies/detect",
        headers=_auth("manager"),
        json={
            "store_id": DB_STORE_A,
            "date_from": _WEEK.isoformat(),
            "date_to": "2026-07-19",
        },
    )
    assert replay.status_code == 200
    assert len(replay.json()["data"]["items"]) == 1


@pytest.mark.security
def test_schedule_api_enforces_role_membership_and_store_scope(schedule_client):
    client, _ = schedule_client
    params = {
        "store_id": DB_STORE_A,
        "date_from": _WEEK.isoformat(),
        "date_to": "2026-07-19",
    }

    assert client.get("/v1/schedules", headers=_auth("staff"), params=params).status_code == 403
    assert client.get("/v1/schedules", headers=_auth("forged"), params=params).status_code == 403
    assert (
        client.get(
            "/v1/schedules",
            headers=_auth("manager"),
            params={**params, "store_id": DB_STORE_B},
        ).status_code
        == 403
    )


@pytest.mark.security
def test_availability_subject_is_always_derived_from_verified_staff_identity(schedule_client):
    client, admin = schedule_client
    cycle_id = _create_cycle(client)
    payload = {
        "expected_version": 0,
        "available_windows": [
            {
                "start_at": datetime(2026, 7, 13, 0, tzinfo=UTC).isoformat(),
                "end_at": datetime(2026, 7, 13, 8, tzinfo=UTC).isoformat(),
            }
        ],
        "idempotency_key": "subject-scope:1",
    }

    assert (
        client.put(
            f"/v1/schedules/cycles/{cycle_id}/availability/me",
            headers=_auth("owner"),
            json=payload,
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/v1/schedules/cycles/{cycle_id}/availability/me",
            headers=_auth("staff-a"),
            json={**payload, "staff_id": _STAFF_B},
        ).status_code
        == 422
    )
    accepted = client.put(
        f"/v1/schedules/cycles/{cycle_id}/availability/me",
        headers=_auth("staff-a"),
        json=payload,
    )
    assert accepted.status_code == 200
    assert accepted.json()["staff_id"] == _STAFF_A
    assert admin.execute(
        "SELECT staff_id FROM schedule_availability_versions WHERE cycle_id=%s",
        (cycle_id,),
    ).fetchall() == [{"staff_id": _STAFF_A}]


class TestTwoStoresOfOneTenantStayApart:
    """🔴 근무표에는 매장을 아는 RLS 가 **하나도 없다** (2026-08-24).

    `pg_policies` 를 DB 에 직접 물었다 — `schedule_cycles`·`shifts`·`schedule_vacancies` 의
    정책은 전부 `tenant_id = app.current_tenant_id()` 뿐이다. 즉 한 테넌트의 두 매장을
    갈라 놓는 것은 질의의 `AND store_id=%s` 이고, 그것은 **모든 역할**에 대해 유일하다
    (점검 세션은 점장·직원 쪽만은 RLS 가 한 번 더 막아 준다 — 여기는 그것도 없다).

    실측: `schedules.py` 의 매장 절 **17곳을 하나씩** `(store_id=%s OR TRUE)` 로 바꿔
    관련 스위트를 돌렸더니 **17번 모두 168건 전부 초록**이었다. 한 곳도 빠짐없이 무검증이다.

    이유는 씨앗이다 — 이 파일의 두 번째 매장은 `DB_STORE_B` = **테넌트 B** 라 RLS 가 먼저
    막는다. 그러니 매장 절이 통째로 빠져도 교차테넌트 테스트는 초록이다.

    ⚠️ 화면으로 옮기면: 점주가 `StoreSwitcher` 로 매장을 바꿨는데 근무표에 **다른 매장의
       주기와 초안**이 함께 뜬다. 화면은 정상으로 렌더되고 목록만 조용히 길어진다.
    """

    #: **A2 에만** 소속된 직원. `_STAFF_A`·`_STAFF_B` 는 A 소속이라 "남의 매장 사람" 을
    #: 재는 데 쓸 수 없다 — 매장 절이 빠져도 통과가 정답이라 뮤테이션이 발화하지 않는다.
    STAFF_A2_ONLY = "schedule-staff-a2-only"

    def _open_second_store(self, pg_admin) -> None:
        pg_admin.execute(
            "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
            (_STORE_A2, DB_TENANT_A),
        )
        for actor, role in ((_MANAGER_A2, "store_manager"), (_STAFF_A, "staff")):
            pg_admin.execute(
                "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
                "VALUES (%s,%s,%s,%s,%s,'active')",
                (str(uuid4()), DB_TENANT_A, actor, _STORE_A2, role),
            )
        # `staff` 는 **테넌트 단위**라 등록은 통과한다. 그 사람을 A 에서 막는 것은
        # 매장 소속 조회뿐이다 — 그래서 두 검사를 따로 넘겨야 이 자리에 닿는다.
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,"
            "self_consent_ref,is_minor) VALUES (%s,%s,%s,%s,'employed','consent:test',false)",
            (str(uuid4()), DB_TENANT_A, self.STAFF_A2_ONLY, self.STAFF_A2_ONLY),
        )
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), DB_TENANT_A, self.STAFF_A2_ONLY, _STORE_A2),
        )

    @staticmethod
    def _read(client: TestClient, token: str, store_id: str) -> dict[str, list[str]]:
        """이 화면이 읽는 **두 축**을 함께 돌려준다.

        🔒 주기만 보면 절반이다 — 뮤테이션 실측에서 주기 질의(L1521)는 잡혔지만 확정 시프트
           질의는 그대로 초록이었다. 점주가 근무표에서 실제로 보는 것은 시프트 쪽이다.
        """

        listing = client.get(
            "/v1/schedules",
            headers=_auth(token),
            params={
                "store_id": store_id,
                "date_from": _WEEK.isoformat(),
                "date_to": "2026-07-19",
            },
        )
        assert listing.status_code == 200, listing.text
        data = listing.json()["data"]
        return {
            "cycles": [str(item["id"]) for item in data["cycles"]],
            "shifts": [str(item["staff_id"]) for item in data["confirmed_shifts"]],
        }

    @classmethod
    def _cycles(cls, client: TestClient, token: str, store_id: str) -> list[str]:
        return cls._read(client, token, store_id)["cycles"]

    @staticmethod
    def _commit_shift(pg_admin, store_id: str, staff_id: str) -> None:
        """확정 시프트 1건. 승인 사슬을 통과시키지 않고 직접 심는다 — 여기서 재는 것은
        승인 흐름이 아니라 **읽기 질의가 매장을 가르는가**이기 때문이다."""

        pg_admin.execute(
            "INSERT INTO shifts(id,tenant_id,store_id,staff_id,start_at,end_at,"
            "break_minutes,role,status) VALUES (%s,%s,%s,%s,%s,%s,0,'staff','committed')",
            (
                str(uuid4()),
                DB_TENANT_A,
                store_id,
                staff_id,
                datetime(2026, 7, 14, 1, tzinfo=UTC),
                datetime(2026, 7, 14, 9, tzinfo=UTC),
            ),
        )

    def test_the_schedule_list_shows_only_the_store_that_was_asked_for(self, schedule_client):
        client, admin = schedule_client
        self._open_second_store(admin)

        at_a = _create_cycle(client)
        at_a2 = _create_cycle(
            client, store_id=_STORE_A2, token="manager-a2", idempotency_key="cycle:a2"
        )
        for cycle_id, token in ((at_a, "manager"), (at_a2, "manager-a2")):
            drafted = client.post(
                f"/v1/schedules/cycles/{cycle_id}/drafts",
                headers=_auth(token),
                json=_draft_payload(0, key=f"draft:{cycle_id}"),
            )
            assert drafted.status_code == 201, drafted.text

        self._commit_shift(admin, DB_STORE_A, _STAFF_A)
        self._commit_shift(admin, _STORE_A2, _STAFF_B)

        first = self._read(client, "owner", DB_STORE_A)
        second = self._read(client, "owner-a2", _STORE_A2)

        assert first["cycles"] == [at_a], (
            "다른 매장의 근무 주기가 이 매장 목록에 섞였다 — 질의의 매장 절이 무시되고 있다. "
            "화면은 정상으로 렌더되고 목록만 조용히 길어진다."
        )
        assert first["shifts"] == [_STAFF_A], (
            "다른 매장의 확정 시프트가 이 매장 근무표에 떴다 — 점주는 자기 매장에 없는 "
            "사람이 근무하는 것으로 본다."
        )
        # 🔒 반대 방향도 본다. 한쪽만 보면 *"항상 A 만 돌려준다"* 는 구현도 통과한다.
        assert second["cycles"] == [at_a2]
        assert second["shifts"] == [_STAFF_B]

    @pytest.mark.security
    def test_a_manager_of_one_store_never_sees_the_other_stores_cycle(self, schedule_client):
        """🔒 점장에게도 RLS 백스톱이 **없다**.

        점검 세션 쪽은 `f02_has_store_role` 이 점장·직원 경로를 한 번 더 막아 준다.
        근무표에는 그 정책이 없으므로, 매장 절이 어긋나면 점장이 자기 매장 화면에서
        **다른 매장의 근무 주기**를 본다 — 403 이 아니라 정상 200 이라 흔적이 없다.
        """

        client, admin = schedule_client
        self._open_second_store(admin)
        at_a = _create_cycle(client)
        at_a2 = _create_cycle(
            client, store_id=_STORE_A2, token="manager-a2", idempotency_key="cycle:a2"
        )

        assert self._cycles(client, "manager", DB_STORE_A) == [at_a]
        assert self._cycles(client, "manager-a2", _STORE_A2) == [at_a2]

    @pytest.mark.security
    def test_another_stores_employee_cannot_be_put_on_this_stores_draft(self, schedule_client):
        """🔒 초안의 담당자는 **그 매장** 소속이어야 한다.

        이 검사는 두 겹이다 — ① `staff` 에 등록된 사람인가(테넌트 단위) ② 그 매장에
        **활성 소속**인가(매장 단위). ②의 매장 절이 빠지면 A2 직원이 A 의 근무표 초안에
        올라간다. 그 사람은 자기가 일하지 않는 매장의 근무를 배정받고, 확정되면 알림까지
        간다 — 거절이 아니라 **정상 201** 이라 흔적이 없다.

        ⚠️ 양성 대조를 함께 둔다. 없으면 403 이 매장 때문인지 다른 전제(주 범위·형식)
           때문인지 구별되지 않는다.
        """

        client, admin = schedule_client
        self._open_second_store(admin)
        cycle_id = _create_cycle(client)

        def _draft(staff_id: str, key: str):
            payload = _draft_payload(0, key=key)
            payload["assignments"][0]["staff_id"] = staff_id
            return client.post(
                f"/v1/schedules/cycles/{cycle_id}/drafts",
                headers=_auth("manager"),
                json=payload,
            )

        outsider = _draft(self.STAFF_A2_ONLY, "draft:outsider")

        assert outsider.status_code == 403, outsider.text
        # 🔒 양성 대조: 같은 요청이 자기 매장 직원에게는 통과한다. 앞선 요청이 거절돼
        #    초안이 생기지 않았으므로 `expected_version` 은 그대로 0 이다.
        assert _draft(_STAFF_A, "draft:insider").status_code == 201

    @staticmethod
    def _seed_confirmed_absence(
        pg_admin, *, store_id: str = DB_STORE_A, staff_id: str = _STAFF_A, day: int = 15
    ) -> None:
        """`_STAFF_A` 가 7/15 근무에 결근한 상태 — 공석 하나가 탐지된다.

        ⚠️ 정정 승인 사슬(요청→승인 이벤트 2건)을 태우지 않는다. 탐지 질의는
           `attendance.status='confirmed_absence'` **또는** 승인된 정정을 받으므로, 여기서
           재는 것(후보가 그 매장 사람인가)에 필요 없는 설정은 두지 않는다.

        ⚠️ 근무 시각은 **KST 로** 그 날이어야 한다 — 탐지 조인이
           `timezone(%s,shift.start_at)::date=attendance.work_date` 다.
        """

        pg_admin.execute(
            "INSERT INTO shifts(id,tenant_id,store_id,staff_id,start_at,end_at,"
            # ⚠️ 휴게 **60분**. 8시간 근무에 0분을 주면 후보 판정이
            #    `insufficient_break` 로 떨어져, **자격 단언이 매장과 무관하게 실패**한다
            #    (실측: `hard_evidence` 에 labor_constraints=fail 로 찍힌다).
            "break_minutes,status) VALUES (%s,%s,%s,%s,%s,%s,60,'committed')",
            (
                str(uuid4()),
                DB_TENANT_A,
                store_id,
                staff_id,
                datetime(2026, 7, day, 1, tzinfo=UTC),
                datetime(2026, 7, day, 9, tzinfo=UTC),
            ),
        )
        pg_admin.execute(
            "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
            "VALUES (%s,%s,%s,%s,%s,'confirmed_absence')",
            (str(uuid4()), DB_TENANT_A, store_id, date(2026, 7, day), staff_id),
        )

    @pytest.mark.security
    def test_another_stores_employee_is_never_offered_this_stores_vacancy(self, schedule_client):
        """🔒 공석 후보는 **그 매장** 직원 중에서만 나온다.

        후보 순위는 세 질의를 겹쳐 만든다 — 그 매장의 주기 · 그 매장 직원 · 그 사람들의
        기존 근무. 매장 절이 빠지면 A2 직원이 A 의 공석 후보로 뜨고, 점장은 그 사람에게
        대타를 부탁하라는 제안을 받는다. 거절이 아니라 **정상 200** 이라 흔적이 없다.

        ⚠️ 공허한 통과 방지를 함께 둔다 — 자기 매장 직원은 실제로 후보로 나와야 한다.
           없으면 *"후보가 아무도 없다"* 도 이 테스트를 통과한다.
        """

        client, admin = schedule_client
        self._open_second_store(admin)
        self._seed_confirmed_absence(admin)

        response = client.post(
            "/v1/vacancies/detect",
            headers=_auth("manager"),
            json={
                "store_id": DB_STORE_A,
                "date_from": _WEEK.isoformat(),
                "date_to": "2026-07-19",
                "timezone": "Asia/Seoul",
            },
        )

        assert response.status_code == 200, response.text
        assert len(response.json()["data"]["items"]) == 1, response.text

        considered = self._snapshot_staff_ids(admin)

        assert self.STAFF_A2_ONLY not in considered, (
            "다른 매장 직원이 이 매장 공석의 후보 심사에 올라왔다 — 점장은 그 사람에게 "
            "대타를 부탁하게 되고, 그 사람은 자기가 일하지 않는 매장의 연락을 받는다."
        )
        # 🔒 공허한 통과 방지: 자기 매장 사람들은 실제로 심사에 오른다(결근 당사자 포함).
        assert considered == {_STAFF_A, _STAFF_B}

    @staticmethod
    def _snapshot_staff_ids(pg_admin) -> set[str]:
        """후보 **스냅샷**에 오른 사람들. 화면의 `candidate_order` 로는 잴 수 없다.

        🔒 `candidate_order` 는 **자격을 통과한 사람만** 담고, 자격의 첫 조건이
           `availability_verified` 다 — 근무가능을 낸 적 없는 직원은 아무도 거기 없다
           (실측: 이 설정에서 `candidate_order == []`). 그 빈 목록에 대고
           *"남의 매장 사람이 없다"* 를 단언하면 **항상 통과**한다.

        스냅샷은 다르다. `rank_vacancy_candidates` 가 자격 불문 **전원**을 돌려주고
        그것이 그대로 아티팩트에 적히므로, 매장 절이 새면 여기서 보인다.
        """

        return set(TestTwoStoresOfOneTenantStayApart._snapshot_by_staff(pg_admin))

    @staticmethod
    def _snapshot_by_staff(pg_admin) -> dict[str, dict[str, object]]:
        row = pg_admin.execute(
            "SELECT payload FROM schedule_vacancy_artifacts "
            "WHERE artifact_kind='candidate_snapshot'"
        ).fetchone()
        assert row is not None, "후보 스냅샷이 없다 — 탐지가 스냅샷을 만들지 않았다"
        return {str(item["staff_id"]): dict(item) for item in row["payload"]["candidates"]}

    @staticmethod
    def _detect(client: TestClient, token: str, store_id: str) -> None:
        response = client.post(
            "/v1/vacancies/detect",
            headers=_auth(token),
            json={
                "store_id": store_id,
                "date_from": _WEEK.isoformat(),
                "date_to": "2026-07-19",
                "timezone": "Asia/Seoul",
            },
        )
        assert response.status_code == 200, response.text

    @staticmethod
    def _board(client: TestClient, token: str, store_id: str) -> dict[str, object]:
        response = client.get(
            "/v1/vacancies",
            headers=_auth(token),
            params={
                "store_id": store_id,
                "date_from": _WEEK.isoformat(),
                "date_to": "2026-07-19",
            },
        )
        assert response.status_code == 200, response.text
        return dict(response.json()["data"])

    @pytest.mark.security
    def test_the_vacancy_board_never_mixes_the_two_stores(self, schedule_client):
        """공석 화면이 한 번에 답하는 **넷이 전부** 매장 절 하나에 걸려 있다:

            탐지 범위        다른 매장의 결근이 이 매장 공석으로 만들어진다
            공석 목록        다른 매장의 공석이 이 매장 목록에 뜬다
            미기록 근태 수    다른 매장의 미기록이 이 매장 숫자에 더해진다
            F03 케이스 참조   다른 매장의 케이스가 이 매장 근거로 붙는다

        넷을 한 테스트에서 함께 본다 — 하나만 고치고 나머지를 놓치는 것이 이 화면의 실제
        실패 모양이다.

        ⚠️ **두 매장을 다 탐지한 뒤에 읽는다.** A 를 탐지한 직후에 읽으면 A2 의 케이스·공석이
           아직 없어서 케이스 참조 절이 답을 가르는지 잴 수 없다(순서가 곧 관측 조건이다).
        """

        client, admin = schedule_client
        self._open_second_store(admin)
        self._seed_confirmed_absence(admin)
        self._seed_confirmed_absence(admin, store_id=_STORE_A2, staff_id=self.STAFF_A2_ONLY, day=16)
        # 미기록 근태는 **A2 에만** 둔다 — A 의 숫자가 0 이어야 절이 살아 있는 것이다.
        admin.execute(
            "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
            "VALUES (%s,%s,%s,%s,%s,'record_missing')",
            (str(uuid4()), DB_TENANT_A, _STORE_A2, date(2026, 7, 17), self.STAFF_A2_ONLY),
        )

        self._detect(client, "manager", DB_STORE_A)
        self._detect(client, "manager-a2", _STORE_A2)

        at_a = self._board(client, "manager", DB_STORE_A)
        at_a2 = self._board(client, "manager-a2", _STORE_A2)

        assert [item["staff_id"] for item in at_a["items"]] == [_STAFF_A], (
            "다른 매장의 결근이 이 매장 공석 목록에 들어왔다 — 점장은 자기 매장에 없는 "
            "사람의 빈자리를 메우려 한다."
        )
        assert at_a["neutral_record_missing_ignored"] == 0, (
            "다른 매장의 미기록 근태가 이 매장 숫자에 더해졌다."
        )
        assert len(at_a["manager_case_refs"]) == 1, (
            "다른 매장의 F03 케이스가 이 매장 근거로 붙었다."
        )
        # 🔒 반대 방향도 본다. 한쪽만 보면 *"항상 A 것만 준다"* 는 구현도 통과한다.
        assert [item["staff_id"] for item in at_a2["items"]] == [self.STAFF_A2_ONLY]
        assert at_a2["neutral_record_missing_ignored"] == 1
        assert set(at_a["manager_case_refs"]).isdisjoint(at_a2["manager_case_refs"])

    @staticmethod
    def _shift_at(pg_admin, *, store_id: str, staff_id: str, day: int) -> None:
        """지나간 근무 하루(KST 10–18시). 후보의 **최근 부담**을 만드는 것이 이 근무의 일이다."""

        pg_admin.execute(
            "INSERT INTO shifts(id,tenant_id,store_id,staff_id,start_at,end_at,"
            # ⚠️ 휴게 **60분**. 8시간 근무에 0분을 주면 후보 판정이
            #    `insufficient_break` 로 떨어져, **자격 단언이 매장과 무관하게 실패**한다
            #    (실측: `hard_evidence` 에 labor_constraints=fail 로 찍힌다).
            "break_minutes,status) VALUES (%s,%s,%s,%s,%s,%s,60,'committed')",
            (
                str(uuid4()),
                DB_TENANT_A,
                store_id,
                staff_id,
                datetime(2026, 7, day, 1, tzinfo=UTC),
                datetime(2026, 7, day, 9, tzinfo=UTC),
            ),
        )

    #: 주기 선택의 **동률 tiebreak** 을 손에 쥐기 위한 고정 id 두 개.
    #:
    #: 🔒 공석이 참조할 주기는 `ORDER BY cycle.week_start DESC, cycle.id LIMIT 1` 로 고른다.
    #:    `week_start` 는 **월요일이어야 한다**(`isodow=1` 체크)라 두 매장이 같은 주를 쓸
    #:    수밖에 없고, 그러면 남는 갈림길은 id 뿐이다. A2 쪽을 **작은 id** 로 두면 매장 절이
    #:    빠졌을 때 A2 주기가 **결정적으로** 이긴다 — uuid4 에 맡기면 뮤테이션이 운에 따라
    #:    발화하고, 그런 측정은 측정이 아니다.
    CYCLE_ID_A2 = "00000000-0000-4000-8000-0000000000a2"
    CYCLE_ID_A = "ffffffff-0000-4000-8000-0000000000a1"

    @staticmethod
    def _cycle_with_id(pg_admin, *, store_id: str, cycle_id: str) -> str:
        """주기를 API 가 아니라 직접 심는다 — id 를 골라야 하기 때문이다(위 참조)."""

        pg_admin.execute(
            "INSERT INTO schedule_cycles(id,tenant_id,store_id,week_start,timezone,"
            "idempotency_key,created_by) VALUES (%s,%s,%s,%s,'Asia/Seoul',%s,'manager')",
            (cycle_id, DB_TENANT_A, store_id, _WEEK, f"cycle-{uuid4()}"),
        )
        return cycle_id

    @staticmethod
    def _availability(pg_admin, *, cycle_id: str, store_id: str, staff_id: str, free: bool) -> None:
        """그 주기에 낸 근무가능 한 장. `free=False` 면 같은 창을 **불가**로 낸다."""

        window = [
            {
                "start_at": datetime(2026, 7, 15, 0, tzinfo=UTC).isoformat(),
                "end_at": datetime(2026, 7, 15, 10, tzinfo=UTC).isoformat(),
            }
        ]
        pg_admin.execute(
            "INSERT INTO schedule_availability_versions(id,tenant_id,store_id,cycle_id,"
            "staff_id,version,available_windows,unavailable_windows,preferences,"
            "payload_hash,idempotency_key,created_by) "
            "VALUES (%s,%s,%s,%s,%s,1,%s::jsonb,%s::jsonb,'{}'::jsonb,%s,%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                store_id,
                cycle_id,
                staff_id,
                Jsonb(window if free else []),
                Jsonb([] if free else window),
                "a" * 64,
                f"availability-{uuid4()}",
                staff_id,
            ),
        )

    @pytest.mark.security
    def test_the_candidate_verdict_is_never_built_from_the_other_stores_facts(
        self, schedule_client
    ):
        """후보 판정에 **다른 매장의 사실**이 섞이면 안 된다.

        후보 한 사람의 판정은 세 질의를 겹쳐 만든다. 앞선 테스트가 **누가** 후보인지를
        고정했다면, 여기는 그 사람에 대해 **무엇을 근거로** 판정하는지를 고정한다:

            공석이 참조할 주기   그 사람이 낸 **근무가능**을 어느 주기에서 읽을지 정한다
            후보의 기존 근무     그 사람의 **최근 부담**을 센다

        두 매장에 정반대 사실을 심어 두 답이 갈리게 한다 — A 에는 "가능", A2 에는 "불가";
        부담은 A 에 하루, A2 에 하루. 매장 절이 살아 있으면 A 것만 읽혀 **자격 있음 ·
        부담 480분**이 나온다.

        🔒 두 주기의 **id 를 손으로 고른 것**이 핵심이다 — 이유는 `CYCLE_ID_A2` 참조.
        """

        client, admin = schedule_client
        self._open_second_store(admin)
        self._seed_confirmed_absence(admin)

        at_a = self._cycle_with_id(admin, store_id=DB_STORE_A, cycle_id=self.CYCLE_ID_A)
        at_a2 = self._cycle_with_id(admin, store_id=_STORE_A2, cycle_id=self.CYCLE_ID_A2)
        self._availability(admin, cycle_id=at_a, store_id=DB_STORE_A, staff_id=_STAFF_B, free=True)
        self._availability(admin, cycle_id=at_a2, store_id=_STORE_A2, staff_id=_STAFF_B, free=False)
        self._shift_at(admin, store_id=DB_STORE_A, staff_id=_STAFF_B, day=11)
        self._shift_at(admin, store_id=_STORE_A2, staff_id=_STAFF_B, day=10)

        self._detect(client, "manager", DB_STORE_A)
        verdict = self._snapshot_by_staff(admin)[_STAFF_B]

        assert verdict["eligible"] is True, (
            "이 매장 주기에 '가능'을 냈는데 자격이 없다고 나왔다 — 다른 매장 주기에 낸 "
            "'불가'가 판정에 쓰였다."
        )
        assert verdict["recent_burden_minutes"] == 480, (
            "최근 부담이 이 매장 근무 하루(480분)와 다르다 — 다른 매장에서 일한 시간이 "
            "이 매장 공정성 계산에 더해졌다."
        )

    @pytest.mark.security
    def test_a_repeated_cycle_request_returns_this_stores_cycle(self, schedule_client):
        """같은 주에 대한 두 번째 요청은 **이 매장의** 주기를 돌려줘야 한다.

        주기 생성은 셋을 차례로 한다 — ① 멱등키로 먼저 찾고 ② 없으면 INSERT 하고
        ③ 그것이 `(tenant, store, week_start)` 에 충돌하면 **주차로 다시 읽는다.**
        ③의 매장 절이 빠지면 같은 주를 쓰는 다른 매장의 주기가 돌아오고, 점장은 남의 매장
        주기 id 를 받아 그 위에 초안을 만들게 된다 — 오류가 아니라 **정상 201** 이다.

        ⚠️ **매장을 하나 더 심는다 — id 가 `DB_STORE_A` 보다 작은 매장을.** 재조회에는
           `ORDER BY` 가 없다(단일 행을 전제하므로 그 자체는 정당하다). 그래서 매장 절을
           잃었을 때 어느 행이 잡히는지는 인덱스 `(tenant_id, store_id, week_start)` 의
           store_id 순서를 따르고, `_STORE_A2`(`aaaaaaaa-2222…`)는 A(`aaaaaaaa-1111…`)보다
           **뒤**라 틀린 답이 잡히지 않는다 — 실측으로 뮤테이션이 통과했다.
           `_STORE_A0`(`00000000…`)가 그 순서를 뒤집어, 틀린 답을 **결정적으로** 만든다.
        """

        client, admin = schedule_client
        self._open_second_store(admin)
        admin.execute(
            "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A0')",
            (_STORE_A0, DB_TENANT_A),
        )
        at_other = self._cycle_with_id(admin, store_id=_STORE_A0, cycle_id=self.CYCLE_ID_A2)
        at_a = _create_cycle(client)

        again = client.post(
            "/v1/schedules/cycles",
            headers=_auth("manager"),
            json={
                "store_id": DB_STORE_A,
                "week_start": _WEEK.isoformat(),
                "timezone": "Asia/Seoul",
                # 🔒 **다른** 멱등키다. 같은 키면 ①에서 끝나 ③에 닿지 않는다.
                "idempotency_key": "cycle:second-try",
            },
        )

        assert again.status_code == 201, again.text
        assert again.json()["id"] == at_a, (
            "같은 주 재요청이 이 매장 주기를 돌려주지 않았다 — 주차 재조회가 매장을 "
            "잃으면 점장이 남의 매장 주기 id 를 받는다."
        )
        assert again.json()["id"] != at_other
