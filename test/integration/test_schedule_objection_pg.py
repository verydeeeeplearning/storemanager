"""직원이 공개된 근무표에 이견을 내고 점주가 답한다 (P71-F022).

확인 영수증은 '봤다'는 기록이라 '이 근무가 틀렸다'는 말을 담지 못했다. 이견은 정확한 공개본에
묶인 별도 기록이고, 근무표를 바꾸지 않는다. 점주의 답도 별도 기록이며, 실제 변경은 기존 초안과
승인 절차를 따른다.
"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.schedule_acknowledgement import ScheduleObjectionResponseCommand
from src.domain.errors import PermissionDenied
from src.infrastructure.api.main import create_app
from src.infrastructure.composition.parts import build_schedule_service

from test.conftest import _APP_DSN, DB_STORE_A, DB_STORE_B, DB_TENANT_A
from test.integration.test_schedule_api_pg import _STAFF_A, _STAFF_B, _auth
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_confirmed_revision_pg import (
    _approve_revision,
    _draft,
    _prepare,
    _worker,
)
from test.integration.test_schedule_participant_acknowledgement_pg import (
    _ack,
    _published,
    _rows,
    _target,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]


def _with_people(state, monkeypatch):
    owner_id = str(uuid4())
    state.admin.execute(
        "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner')", (owner_id, DB_TENANT_A)
    )
    state.admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,NULL,'owner','active')",
        (str(uuid4()), DB_TENANT_A, owner_id),
    )
    identities = {
        "manager": ProductIdentity(DB_TENANT_A, owner_id, "owner", DB_STORE_A),
        "staff-a": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_A),
        "staff-b": ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_A),
        "wrong-store": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_B),
    }
    monkeypatch.setenv("DATABASE_URL", _APP_DSN)
    service = build_schedule_service()
    assert service is not None
    state.people = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            schedule_service=service,
        )
    )
    return state


def _object(state, target, *, token="staff-a", key="objection-1", **changes):
    body = {
        "expected_draft_version": target["draft_version"],
        "expected_content_sha256": target["content_sha256"],
        "reason": "이 시간에는 수업이 있어 근무할 수 없습니다",
        "idempotency_key": key,
        **changes,
    }
    return state.people.post(
        f"/v1/schedules/confirmations/{target['confirmation_id']}/objections",
        headers=_auth(token),
        json=body,
    )


def _manager_list(state, cycle_id, token="manager"):
    return state.people.get(f"/v1/schedules/cycles/{cycle_id}/objections", headers=_auth(token))


def _respond(state, objection_id, *, token="manager", key="response-1", **changes):
    return state.people.post(
        f"/v1/schedules/objections/{objection_id}/response",
        headers=_auth(token),
        json={
            "outcome": "revision_planned",
            "note": "다음 주 초안에서 조정하겠습니다",
            "idempotency_key": key,
            **changes,
        },
    )


def _count(state, table: str) -> int:
    return int(state.admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"])  # noqa: S608


def _published_with_people(schedule_client, app_conn_factory, monkeypatch):
    return _with_people(_published(schedule_client, app_conn_factory, monkeypatch), monkeypatch)


def test_an_employee_objection_is_recorded_for_the_exact_publication_and_the_manager_sees_it(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published_with_people(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    shifts_before = _count(state, "shifts")

    created = _object(state, target, assignment_id=target["own_shifts"][0]["assignment_id"])

    assert created.status_code == 201, created.text
    objection = created.json()
    assert objection["confirmation_id"] == target["confirmation_id"]
    assert objection["draft_version"] == target["draft_version"]
    assert objection["state"] == "open" and objection["response"] is None
    # An objection is not an acknowledgement and does not change the schedule.
    assert _rows(state) == []
    assert _count(state, "shifts") == shifts_before

    listed = _manager_list(state, target["cycle_id"])
    assert listed.status_code == 200, listed.text
    (item,) = listed.json()["items"]
    assert item["objection_id"] == objection["objection_id"]
    assert item["staff_id"] == _STAFF_A
    assert item["current"] is True and item["response"] is None
    assert item["reason"].startswith("이 시간에는")


def test_the_same_key_replays_and_a_changed_reason_is_a_conflict(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published_with_people(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    first = _object(state, target)
    assert first.status_code == 201, first.text
    again = _object(state, target)
    assert again.status_code == 200 and again.json()["objection_id"] == first.json()["objection_id"]
    changed = _object(state, target, reason="다른 이유")
    assert changed.status_code == 409, changed.text
    assert _count(state, "schedule_participant_objections") == 1


def test_a_stale_version_or_hash_cannot_carry_an_objection(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published_with_people(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    assert (
        _object(state, target, expected_draft_version=target["draft_version"] + 1).status_code
        == 409
    )
    assert _object(state, target, expected_content_sha256="b" * 64, key="k2").status_code == 409
    assert _count(state, "schedule_participant_objections") == 0


def test_an_assignment_that_is_not_the_employees_own_is_refused(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published_with_people(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    refused = _object(state, target, assignment_id="not-my-assignment")
    assert refused.status_code == 422, refused.text
    assert _count(state, "schedule_participant_objections") == 0


def test_only_the_staff_of_that_store_can_object_and_only_managers_can_read_all(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published_with_people(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    assert _object(state, target, token="wrong-store", key="k3").status_code == 403
    assert _object(state, target, token="manager", key="k4").status_code == 403
    assert _object(state, target).status_code == 201
    assert _manager_list(state, target["cycle_id"], token="staff-a").status_code == 403
    assert _manager_list(state, target["cycle_id"], token="staff-b").status_code == 403


def test_the_manager_answers_once_and_the_employee_reads_the_answer(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published_with_people(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    objection = _object(state, target).json()

    assert _respond(state, objection["objection_id"], token="staff-a").status_code == 403
    answered = _respond(state, objection["objection_id"])
    assert answered.status_code == 201, answered.text
    assert answered.json()["outcome"] == "revision_planned"
    replay = _respond(state, objection["objection_id"])
    assert replay.status_code == 200 and replay.json() == answered.json()
    second = _respond(state, objection["objection_id"], key="response-2", outcome="noted_no_change")
    assert second.status_code == 409, second.text
    assert _count(state, "schedule_objection_responses") == 1

    (item,) = _manager_list(state, target["cycle_id"]).json()["items"]
    assert item["response"]["outcome"] == "revision_planned"
    mine = state.people.get(
        "/v1/schedules/objections/me", headers=_auth("staff-a"), params={"store_id": DB_STORE_A}
    )
    assert mine.status_code == 200, mine.text
    (own,) = mine.json()["items"]
    assert own["objection_id"] == objection["objection_id"]
    assert own["response"]["note"].startswith("다음 주")
    # Another employee does not see this objection.
    others = state.people.get(
        "/v1/schedules/objections/me", headers=_auth("staff-b"), params={"store_id": DB_STORE_A}
    )
    assert others.json()["items"] == []


def test_an_objection_to_an_older_version_stays_visible_but_is_not_current(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published_with_people(schedule_client, app_conn_factory, monkeypatch)
    original = _target(state)
    assert _object(state, original).status_code == 201
    assert _ack(state, original).status_code == 200

    revision = _prepare(state, _draft(state))
    _approve_revision(revision)
    assert _worker(app_conn_factory).dispatch(state.scope, worker_id="objection-revision") == 2

    (item,) = _manager_list(state, original["cycle_id"]).json()["items"]
    assert item["current"] is False
    assert item["draft_version"] == original["draft_version"]
    # The old version can no longer take a new objection.
    assert _object(state, original, key="late").status_code == 409


def test_a_manager_of_another_store_cannot_read_or_answer_the_objection(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published_with_people(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    objection = _object(state, target).json()
    other = str(uuid4())
    second_store = str(uuid4())
    state.admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'2호점')", (second_store, DB_TENANT_A)
    )
    state.admin.execute(
        "INSERT INTO users(id,tenant_id,store_id,role) VALUES (%s,%s,%s,'store_manager')",
        (other, DB_TENANT_A, second_store),
    )
    state.admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'store_manager','active')",
        (str(uuid4()), DB_TENANT_A, other, second_store),
    )
    stranger = ProductIdentity(DB_TENANT_A, other, "store_manager", second_store)
    with pytest.raises(PermissionDenied):
        state.receipts.objections_for_manager(stranger, cycle_id=target["cycle_id"])
    with pytest.raises(PermissionDenied):
        state.receipts.respond_to_objection(
            stranger,
            ScheduleObjectionResponseCommand(
                objection_id=objection["objection_id"],
                outcome="noted_no_change",
                note="다른 매장 점주",
                idempotency_key="stranger-1",
            ),
        )
    assert _count(state, "schedule_objection_responses") == 0
