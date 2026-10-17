# ruff: noqa: E501
"""결원 한 자리는 유효한 회신 하나만 점유한다 (PLAN71 R3-A, RT-02, REV-06).

## 무엇을 확인하나

- 두 후보가 모두 가능하다고 답해도, 선정 제안은 한 후보에게만 성립한다. 두 번째는 409(자리 점유됨)이다.
- 점유한 후보가 철회하거나 불가로 바꾸면, 다음 선정이 그 점유를 풀고 자리를 가져간다.
- 같은 후보의 새 회신은 새 점유가 된다. 풀린 점유를 다시 살리지 않는다.
- 같은 후보를 다른 멱등 키로 다시 선정해도 점유는 하나이다.
- 두 점주 요청이 동시에 다른 후보를 선정해도 하나만 성립한다.
- 장부 행에는 로그인한 점주나 점장 이름이 남고, run은 비어 있다.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.value_objects.approval import canonical_payload_hash
from src.infrastructure.api.main import create_app
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.vacancy_seat import claim_vacancy_seat

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_schedule_api_pg import (
    _MANAGER,
    _NOW,
    _OWNER,
    _STAFF_A,
    _STAFF_B,
    _auth,
)
from test.integration.test_schedule_api_pg import _create_cycle as create_cycle

pytestmark = pytest.mark.integration

_STAFF_C = "staff-c"
_SECOND_MANAGER = "schedule-manager-two"


@pytest.fixture
def seat_client(pg_admin, app_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A')", (DB_STORE_A, DB_TENANT_A)
    )
    for actor, role in (
        (_OWNER, "owner"),
        (_MANAGER, "store_manager"),
        (_SECOND_MANAGER, "store_manager"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A, role),
        )
    for staff_id in (_STAFF_A, _STAFF_B, _STAFF_C):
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
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "manager-two": ProductIdentity(DB_TENANT_A, _SECOND_MANAGER, "store_manager", DB_STORE_A),
        "staff-a": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_A),
        "staff-b": ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_A),
        "staff-c": ProductIdentity(DB_TENANT_A, _STAFF_C, "staff", DB_STORE_A),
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


def open_vacancy(seat_client):
    """결원 하나와 가능한 후보 두 명(B, C). 후보의 회신은 아직 없다."""
    client, admin = seat_client
    cycle_id = create_cycle(client)
    start, end = datetime(2026, 7, 15, 0, tzinfo=UTC), datetime(2026, 7, 15, 8, tzinfo=UTC)
    for who in ("staff-b", "staff-c"):
        response = client.put(
            f"/v1/schedules/cycles/{cycle_id}/availability/me",
            headers=_auth(who),
            json={
                "expected_version": 0,
                "available_windows": [{"start_at": start.isoformat(), "end_at": end.isoformat()}],
                "idempotency_key": f"seat:availability:{who}",
            },
        )
        assert response.status_code == 200, response.text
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
        "VALUES (%s,%s,%s,%s,%s,'evidence:seat-absence',%s,%s,%s,%s,%s,%s,%s)",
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
            f"seat:vacancy:{vacancy}",
            _MANAGER,
            _NOW,
        ),
    )
    payload = {
        "candidates": [
            {"staff_id": _STAFF_B, "eligible": True},
            {"staff_id": _STAFF_C, "eligible": True},
        ]
    }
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
            f"seat:snapshot:{vacancy}",
        ),
    )
    return vacancy


def reply(client, who, vacancy, answer="available", key=None):
    result = client.post(
        f"/v1/vacancies/{vacancy}/responses/me",
        headers=_auth(who),
        json={"response": answer, "idempotency_key": key or f"seat:reply:{who}:{answer}:{uuid4()}"},
    )
    assert result.status_code == 201, result.text
    return result.json()["id"]


def select(client, who, vacancy, candidate, key=None, token="manager"):
    return client.post(
        f"/v1/vacancies/{vacancy}/selection-proposals",
        headers=_auth(token),
        json={"candidate_id": candidate, "idempotency_key": key or f"seat:select:{who}:{uuid4()}"},
    )


def ledger(admin, vacancy):
    demand = admin.execute(
        "SELECT * FROM manager_demands WHERE source_ref=%s", (f"vacancy:{vacancy}",)
    ).fetchone()
    allocations = (
        []
        if demand is None
        else admin.execute(
            "SELECT * FROM manager_demand_allocations WHERE demand_id=%s ORDER BY created_at",
            (demand["demand_id"],),
        ).fetchall()
    )
    return demand, allocations


def selection_count(admin, vacancy):
    return admin.execute(
        "SELECT count(*) AS n FROM schedule_vacancy_artifacts "
        "WHERE vacancy_id=%s AND artifact_kind='selection_proposal'",
        (vacancy,),
    ).fetchone()["n"]


def test_a_second_candidate_cannot_take_a_seat_a_standing_reply_holds(seat_client):
    client, admin = seat_client
    vacancy = open_vacancy(seat_client)
    reply(client, "staff-b", vacancy)
    reply(client, "staff-c", vacancy)
    assert select(client, "b", vacancy, _STAFF_B).status_code == 201
    taken = select(client, "c", vacancy, _STAFF_C)
    assert taken.status_code == 409 and taken.json()["detail"] == "vacancy_seat_taken"
    demand, allocations = ledger(admin, vacancy)
    assert demand["quantity"] == 1 and demand["kind"] == "staffing"
    assert len(allocations) == 1 and allocations[0]["released"] == 0
    assert selection_count(admin, vacancy) == 1


def test_a_withdrawal_frees_the_seat_for_the_next_selection(seat_client):
    client, admin = seat_client
    vacancy = open_vacancy(seat_client)
    reply(client, "staff-b", vacancy)
    reply(client, "staff-c", vacancy)
    assert select(client, "b", vacancy, _STAFF_B).status_code == 201
    withdrawn = client.post(
        f"/v1/vacancies/{vacancy}/withdrawals/me",
        headers=_auth("staff-b"),
        json={"reason": "일정이 바뀜", "idempotency_key": f"seat:withdraw:{uuid4()}"},
    )
    assert withdrawn.status_code == 201
    assert select(client, "c", vacancy, _STAFF_C).status_code == 201
    _, allocations = ledger(admin, vacancy)
    assert [(row["released"], row["quantity"]) for row in allocations] == [(1, 1), (0, 1)]
    assert selection_count(admin, vacancy) == 2


def test_changing_the_answer_to_unavailable_also_frees_the_seat(seat_client):
    client, admin = seat_client
    vacancy = open_vacancy(seat_client)
    reply(client, "staff-b", vacancy)
    reply(client, "staff-c", vacancy)
    assert select(client, "b", vacancy, _STAFF_B).status_code == 201
    reply(client, "staff-b", vacancy, answer="unavailable")
    assert select(client, "c", vacancy, _STAFF_C).status_code == 201
    _, allocations = ledger(admin, vacancy)
    assert [row["released"] for row in allocations] == [1, 0]


def test_a_new_reply_of_the_same_candidate_is_a_new_claim_and_never_revives_the_old_one(
    seat_client,
):
    client, admin = seat_client
    vacancy = open_vacancy(seat_client)
    reply(client, "staff-b", vacancy)
    reply(client, "staff-c", vacancy)
    assert select(client, "b", vacancy, _STAFF_B).status_code == 201
    client.post(
        f"/v1/vacancies/{vacancy}/withdrawals/me",
        headers=_auth("staff-b"),
        json={"reason": "일정이 바뀜", "idempotency_key": f"seat:withdraw:{uuid4()}"},
    )
    assert select(client, "c", vacancy, _STAFF_C).status_code == 201
    client.post(
        f"/v1/vacancies/{vacancy}/withdrawals/me",
        headers=_auth("staff-c"),
        json={"reason": "일정이 바뀜", "idempotency_key": f"seat:withdraw:{uuid4()}"},
    )
    reply(client, "staff-b", vacancy)
    assert select(client, "b", vacancy, _STAFF_B).status_code == 201
    _, allocations = ledger(admin, vacancy)
    assert [row["released"] for row in allocations] == [1, 1, 0]
    assert len({row["source_ref"] for row in allocations}) == 3


def test_selecting_the_same_candidate_again_keeps_one_claim(seat_client):
    client, admin = seat_client
    vacancy = open_vacancy(seat_client)
    reply(client, "staff-b", vacancy)
    assert select(client, "b", vacancy, _STAFF_B).status_code == 201
    assert select(client, "b", vacancy, _STAFF_B).status_code == 201
    _, allocations = ledger(admin, vacancy)
    assert len(allocations) == 1 and allocations[0]["released"] == 0


def test_two_owner_requests_for_different_candidates_at_once_leave_exactly_one_selection(
    seat_client,
):
    client, admin = seat_client
    vacancy = open_vacancy(seat_client)
    reply(client, "staff-b", vacancy)
    reply(client, "staff-c", vacancy)
    barrier = Barrier(2)

    def attempt(candidate, token):
        barrier.wait()
        return select(client, candidate, vacancy, candidate, token=token).status_code

    with ThreadPoolExecutor(2) as pool:
        codes = sorted(
            f.result(timeout=60)
            for f in [
                pool.submit(attempt, _STAFF_B, "manager"),
                pool.submit(attempt, _STAFF_C, "manager-two"),
            ]
        )
    assert codes == [201, 409]
    demand, allocations = ledger(admin, vacancy)
    assert len(allocations) == 1 and allocations[0]["released"] == 0
    assert selection_count(admin, vacancy) == 1


def test_a_claim_whose_reply_no_longer_exists_does_not_hold_the_seat(seat_client, app_conn_factory):
    client, admin = seat_client
    vacancy = open_vacancy(seat_client)
    manager = ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A)
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, _MANAGER, "store_manager").apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT * FROM schedule_vacancies WHERE id=%s", (vacancy,))
            claim_vacancy_seat(cur, manager, cur.fetchone(), response_id=str(uuid4()))
    assert len(ledger(admin, vacancy)[1]) == 1
    reply(client, "staff-b", vacancy)
    assert select(client, "b", vacancy, _STAFF_B).status_code == 201
    _, allocations = ledger(admin, vacancy)
    assert [row["released"] for row in allocations] == [1, 0]


@pytest.mark.security
def test_the_claim_is_written_in_the_signed_in_managers_name_without_a_run(seat_client):
    client, admin = seat_client
    vacancy = open_vacancy(seat_client)
    reply(client, "staff-b", vacancy)
    assert select(client, "b", vacancy, _STAFF_B, token="manager-two").status_code == 201
    demand, allocations = ledger(admin, vacancy)
    assert demand["opened_by_actor_id"] == allocations[0]["created_by_actor_id"] == _SECOND_MANAGER
    assert demand["opened_by_run_id"] is None and allocations[0]["created_by_run_id"] is None


@pytest.mark.security
def test_a_candidate_session_cannot_write_or_read_the_seat_ledger(seat_client):
    client, admin = seat_client
    vacancy = open_vacancy(seat_client)
    reply(client, "staff-b", vacancy)
    assert select(client, "b", vacancy, _STAFF_B).status_code == 201
    forbidden = client.post(
        f"/v1/vacancies/{vacancy}/selection-proposals",
        headers=_auth("staff-c"),
        json={"candidate_id": _STAFF_C, "idempotency_key": f"seat:staff:{uuid4()}"},
    )
    assert forbidden.status_code == 403
    _, allocations = ledger(admin, vacancy)
    assert len(allocations) == 1


def test_selection_and_seat_claim_roll_back_when_case_projection_fails(seat_client, monkeypatch):
    client, admin = seat_client
    vacancy = open_vacancy(seat_client)
    reply(client, "staff-b", vacancy)
    before = admin.execute("SELECT count(*) AS n FROM manager_case_events").fetchone()["n"]

    def unavailable(*args, **kwargs):
        raise RuntimeError("synthetic Case projection failure")

    monkeypatch.setattr(PostgresFeatureCaseProjector, "_transition_case", unavailable)
    with pytest.raises(RuntimeError, match="Case projection failure"):
        select(client, "b", vacancy, _STAFF_B)
    assert selection_count(admin, vacancy) == 0
    assert ledger(admin, vacancy) == (None, [])
    assert admin.execute("SELECT count(*) AS n FROM manager_case_events").fetchone()["n"] == before
