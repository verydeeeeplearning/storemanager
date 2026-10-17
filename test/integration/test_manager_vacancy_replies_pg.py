"""운영 매니저가 현재 회신의 상태와 가능 시간을 읽고 개인 사유를 받지 않습니다."""

import json
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.builders import make_identity
from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_schedule_api_pg import _MANAGER, _STAFF_B, _auth
from test.integration.test_vacancy_seat_pg import open_vacancy, reply, select
from test.integration.test_vacancy_seat_pg import seat_client as seat_client

pytestmark = [pytest.mark.integration, pytest.mark.security]
WINDOW = {"start_at": "2026-07-15T01:00:00Z", "end_at": "2026-07-15T08:00:00Z"}


@pytest.fixture
def staffing_reader(seat_client, app_conn_factory):
    _client, admin = seat_client
    admin.execute("UPDATE stores SET onboarding_state='STORE_ACTIVE'")
    admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), DB_TENANT_A),
    )
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        store_id=DB_STORE_A,
        actor_id=_MANAGER,
        caller_actor_id=_MANAGER,
        actor_role="store_manager",
        authority_context={"manager_feature_id": "F03", "manager_business_date": "2026-07-14"},
    )
    return PostgresManagerWorkSources(
        app_conn_factory, expected_grant_sources=("bizinfo",)
    ), identity


def read(staffing_reader):
    reader, identity = staffing_reader
    return reader.read(identity, GucTenantScope(DB_TENANT_A))["data"]["vacancies"]


def test_latest_replies_include_partial_times_without_staff_identity_or_private_reason(
    seat_client, staffing_reader
):
    client, admin = seat_client
    vacancy = open_vacancy(seat_client)
    old = reply(client, "staff-b", vacancy)
    latest = reply(client, "staff-b", vacancy, answer="unavailable")
    partial = client.post(
        f"/v1/vacancies/{vacancy}/responses/me",
        headers=_auth("staff-c"),
        json={
            "response": "partially_available",
            "available_windows": [WINDOW],
            "note": "private synthetic medical reason",
            "idempotency_key": "reader-partial",
        },
    )
    assert partial.status_code == 201, partial.text
    before = admin.execute("SELECT count(*) AS n FROM schedule_vacancy_artifacts").fetchone()["n"]
    [item] = read(staffing_reader)
    assert item["vacancy_ref"] == f"state:schedule_vacancies:{vacancy}"
    responses = {r["response_ref"]: r for r in item["responses"]}
    assert f"state:schedule_vacancy_artifacts:{old}" not in responses
    assert (
        responses[f"state:schedule_vacancy_artifacts:{latest}"]["response_state"] == "unavailable"
    )
    latest_data = responses[f"state:schedule_vacancy_artifacts:{latest}"]
    assert latest_data["superseded_response_count"] == 1
    assert datetime.fromisoformat(latest_data["latest_event_at"]).tzinfo is not None
    partial_data = responses[f"state:schedule_vacancy_artifacts:{partial.json()['id']}"]
    assert partial_data["response_state"] == "partially_available"
    assert partial_data["superseded_response_count"] == 0
    assert partial_data["available_windows"] == [WINDOW]
    encoded = json.dumps(item)
    for forbidden in ("staff_id", "display_name", "staff-b", "staff-c", "medical", "note", "rank"):
        assert forbidden not in encoded
    assert (
        admin.execute("SELECT count(*) AS n FROM schedule_vacancy_artifacts").fetchone()["n"]
        == before
    )


def test_a_withdrawn_selection_is_not_reported_as_a_current_promise_or_assignment(
    seat_client, staffing_reader
):
    client, _admin = seat_client
    vacancy = open_vacancy(seat_client)
    response = reply(client, "staff-b", vacancy)
    assert select(client, "b", vacancy, _STAFF_B).status_code == 201
    [before] = read(staffing_reader)
    assert before["selected_response_ref"] == f"state:schedule_vacancy_artifacts:{response}"
    assert before["selection_current"] is True
    withdrawn = client.post(
        f"/v1/vacancies/{vacancy}/withdrawals/me",
        headers=_auth("staff-b"),
        json={"reason": "private synthetic reason", "idempotency_key": "reader-withdraw"},
    )
    assert withdrawn.status_code == 201, withdrawn.text
    [after] = read(staffing_reader)
    assert after["selection_current"] is False
    assert after["responses"][0]["response_state"] == "withdrawn"
    assert after["effect_capability"] == "PROPOSAL_ONLY"


def test_reply_reading_keeps_date_store_and_current_membership_boundaries(
    seat_client, staffing_reader
):
    _client, admin = seat_client
    open_vacancy(seat_client)
    reader, identity = staffing_reader
    other_week = replace(
        identity,
        authority_context={
            "manager_feature_id": "F03",
            "manager_business_date": "2026-07-21",
        },
    )
    assert reader.read(other_week, GucTenantScope(DB_TENANT_A))["coverage"] == "unknown"
    with pytest.raises(PermissionDenied):
        reader.read(replace(identity, store_id=str(uuid4())), GucTenantScope(DB_TENANT_A))
    admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (_MANAGER,))
    with pytest.raises(PermissionDenied):
        read(staffing_reader)
