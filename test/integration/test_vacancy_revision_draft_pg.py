"""결원에서 선택한 후보로 확정 근무표의 개정 초안을 만든다 (P71-F019).

결원 선택은 자리 점유까지만 이어졌고, 선택한 후보가 실제 근무표에 들어가는 길이 없었다. 점주가
확정 근무표를 직접 열어 담당자를 손으로 바꿔야 했다. 이 파일은 서버가 확정 근무표에서 결원이 난
배정만 선택한 후보로 바꾼 개정 초안을 만들고, 그 초안이 기존 승인 절차를 그대로 거쳐야 근무표가
바뀌는지를 확인한다. 개정 초안을 만드는 것만으로는 확정 근무가 바뀌지 않는다.
"""

from __future__ import annotations

from datetime import date
from uuid import uuid4

import pytest

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_schedule_api_pg import _STAFF_A, _STAFF_B, _auth
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_confirmed_revision_pg import (
    _approve_revision,
    _initial,
    _prepare,
    _publication,
    _worker,
)

pytestmark = pytest.mark.integration


def _open_vacancy_with_selection(state, *, candidate="staff-b", candidate_id=_STAFF_B):
    """확정 근무표의 staff-a 배정이 결원이 되고, staff-b가 가능하다고 답해 선택된 상태."""
    client, admin = state.client, state.admin
    cycle_id = state.prepared["cycle_id"]
    admin.execute(
        "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,%s,%s,'confirmed_absence')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, date(2026, 7, 13), _STAFF_A),
    )
    availability = client.put(
        f"/v1/schedules/cycles/{cycle_id}/availability/me",
        headers=_auth(candidate),
        json={
            "expected_version": 0,
            "available_windows": [
                {"start_at": "2026-07-13T00:00:00Z", "end_at": "2026-07-13T08:00:00Z"}
            ],
            "idempotency_key": f"f019:availability:{candidate}",
        },
    )
    assert availability.status_code == 200, availability.text
    detected = state.runtime.post(
        "/v1/vacancies/detect",
        headers=_auth("requester"),
        json={
            "store_id": DB_STORE_A,
            "date_from": "2026-07-13",
            "date_to": "2026-07-13",
            "timezone": "Asia/Seoul",
        },
    )
    assert detected.status_code == 200, detected.text
    vacancy_id = str(
        admin.execute(
            "SELECT id FROM schedule_vacancies WHERE staff_id=%s", (_STAFF_A,)
        ).fetchone()["id"]
    )
    replied = client.post(
        f"/v1/vacancies/{vacancy_id}/responses/me",
        headers=_auth(candidate),
        json={"response": "available", "idempotency_key": f"f019:reply:{candidate}"},
    )
    assert replied.status_code == 201, replied.text
    selected = state.runtime.post(
        f"/v1/vacancies/{vacancy_id}/selection-proposals",
        headers=_auth("requester"),
        json={"candidate_id": candidate_id, "idempotency_key": f"f019:select:{candidate}"},
    )
    assert selected.status_code == 201, selected.text
    return vacancy_id, selected.json()["id"]


def _revise(state, vacancy_id, selection_id, *, token="requester", **extra):
    caller = state.runtime if token == "requester" else state.client
    return caller.post(
        f"/v1/vacancies/{vacancy_id}/revision-drafts",
        headers=_auth(token),
        json={"selection_proposal_id": selection_id, **extra},
    )


def test_the_server_swaps_only_the_vacated_assignment_for_the_selected_candidate(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    before = _publication(state)
    vacancy_id, selection_id = _open_vacancy_with_selection(state)

    created = _revise(state, vacancy_id, selection_id)

    assert created.status_code == 201, created.text
    draft = created.json()
    assert draft["version"] == 2 and draft["base_version"] == 1
    (assignment,) = draft["assignments"]
    assert assignment["assignment_id"] == "assignment-a"
    assert assignment["staff_id"] == _STAFF_B
    assert assignment["start_at"].startswith("2026-07-13T00:00:00")
    assert assignment["end_at"].startswith("2026-07-13T08:00:00")
    assert assignment["availability_basis"] == "employee_submission"
    assert draft["approval_ready"] is True, draft["blocking_inputs"]
    # 개정 초안만으로는 확정 근무가 바뀌지 않는다.
    assert _publication(state) == before
    cycle = state.admin.execute("SELECT confirmed_version FROM schedule_cycles").fetchone()
    assert cycle["confirmed_version"] == 1


def test_asking_again_returns_the_same_draft_and_makes_no_new_version(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, selection_id = _open_vacancy_with_selection(state)
    first = _revise(state, vacancy_id, selection_id)
    assert first.status_code == 201, first.text

    again = _revise(state, vacancy_id, selection_id)

    assert again.status_code in {200, 201}, again.text
    assert again.json()["id"] == first.json()["id"]
    count = state.admin.execute("SELECT count(*) AS n FROM schedule_draft_versions").fetchone()
    assert count["n"] == 2


def test_the_client_cannot_name_the_assignment_the_staff_or_the_times(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, selection_id = _open_vacancy_with_selection(state)
    for extra in (
        {"staff_id": _STAFF_B},
        {"assignment_id": "assignment-a"},
        {"start_at": "2026-07-13T00:00:00Z"},
        {"assignments": []},
    ):
        assert _revise(state, vacancy_id, selection_id, **extra).status_code == 422
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_draft_versions").fetchone()["n"]
        == 1
    )
    # 대조: 같은 요청에서 군더더기를 빼면 만들어진다.
    assert _revise(state, vacancy_id, selection_id).status_code == 201


def test_an_unknown_selection_is_refused_and_writes_nothing(schedule_client, app_conn_factory):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, _ = _open_vacancy_with_selection(state)
    refused = _revise(state, vacancy_id, str(uuid4()))
    assert refused.status_code == 422, refused.text
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_draft_versions").fetchone()["n"]
        == 1
    )


def test_a_candidate_who_withdrew_after_the_selection_cannot_be_put_on_the_schedule(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, selection_id = _open_vacancy_with_selection(state)
    withdrawn = state.client.post(
        f"/v1/vacancies/{vacancy_id}/withdrawals/me",
        headers=_auth("staff-b"),
        json={"reason": "일정이 바뀜", "idempotency_key": f"f019:withdraw:{uuid4()}"},
    )
    assert withdrawn.status_code == 201, withdrawn.text

    refused = _revise(state, vacancy_id, selection_id)

    assert refused.status_code in {409, 422}, refused.text
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_draft_versions").fetchone()["n"]
        == 1
    )


def test_a_later_unavailable_reply_also_stops_the_revision(schedule_client, app_conn_factory):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, selection_id = _open_vacancy_with_selection(state)
    changed = state.client.post(
        f"/v1/vacancies/{vacancy_id}/responses/me",
        headers=_auth("staff-b"),
        json={"response": "unavailable", "idempotency_key": f"f019:no:{uuid4()}"},
    )
    assert changed.status_code == 201, changed.text

    refused = _revise(state, vacancy_id, selection_id)

    assert refused.status_code in {409, 422}, refused.text
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_draft_versions").fetchone()["n"]
        == 1
    )


def test_a_schedule_that_already_has_a_newer_draft_is_a_conflict(schedule_client, app_conn_factory):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, selection_id = _open_vacancy_with_selection(state)
    newer = state.runtime.post(
        f"/v1/schedules/cycles/{state.prepared['cycle_id']}/drafts",
        headers=_auth("requester"),
        json={
            "expected_version": 1,
            "assignments": [
                {
                    "assignment_id": "assignment-a",
                    "staff_id": _STAFF_A,
                    "start_at": "2026-07-13T02:00:00Z",
                    "end_at": "2026-07-13T06:00:00Z",
                    "break_minutes": 30,
                    "availability_basis": "manager_attestation",
                    "availability_ref": "manager-attestation:test",
                }
            ],
            "uncovered_slots": [],
            "soft_tradeoffs": [],
            "ruleset_version": "labor-rules:test-v1",
            "idempotency_key": "f019:newer-draft",
        },
    )
    assert newer.status_code == 201, newer.text

    refused = _revise(state, vacancy_id, selection_id)

    assert refused.status_code == 409, refused.text


@pytest.mark.parametrize(("token", "expected"), [("staff-b", 403), ("staff-a", 403)])
def test_only_a_manager_of_the_store_can_make_the_revision(
    schedule_client, app_conn_factory, token, expected
):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, selection_id = _open_vacancy_with_selection(state)
    assert _revise(state, vacancy_id, selection_id, token=token).status_code == expected
    assert _revise(state, vacancy_id, selection_id, token="manager-a2").status_code == 403
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_draft_versions").fetchone()["n"]
        == 1
    )


def test_the_revision_goes_through_the_normal_approval_and_only_then_changes_the_schedule(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, selection_id = _open_vacancy_with_selection(state)
    draft = _revise(state, vacancy_id, selection_id).json()

    revision = _prepare(state, draft)
    _approve_revision(revision)
    assert _worker(app_conn_factory).dispatch(state.scope, worker_id="f019-revision") > 0

    rows = _publication(state)
    committed = [row for row in rows if row["status"] == "committed"]
    assert [row["staff_id"] for row in committed] == [_STAFF_B]
    assert committed[0]["schedule_assignment_id"] == "assignment-a"
    superseded = [row for row in rows if row["status"] == "superseded"]
    assert [row["staff_id"] for row in superseded] == [_STAFF_A]
    cycle = state.admin.execute("SELECT confirmed_version FROM schedule_cycles").fetchone()
    assert cycle["confirmed_version"] == 2


def test_the_vacancy_detail_points_at_its_revision_draft(schedule_client, app_conn_factory):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, selection_id = _open_vacancy_with_selection(state)
    before = state.runtime.get(f"/v1/vacancies/{vacancy_id}", headers=_auth("requester"))
    assert before.status_code == 200, before.text
    assert before.json()["data"]["revision_draft"] is None
    assert "create_revision_draft" in before.json()["available_actions"]

    draft = _revise(state, vacancy_id, selection_id).json()

    after = state.runtime.get(f"/v1/vacancies/{vacancy_id}", headers=_auth("requester"))
    assert "create_revision_draft" not in after.json()["available_actions"]
    pointer = after.json()["data"]["revision_draft"]
    assert pointer == {
        "draft_id": draft["id"],
        "cycle_id": state.prepared["cycle_id"],
        "version": 2,
        "selection_proposal_id": selection_id,
    }


def test_only_a_selection_proposal_can_start_a_revision(schedule_client, app_conn_factory):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, _ = _open_vacancy_with_selection(state)
    reply_id = str(
        state.admin.execute(
            "SELECT id FROM schedule_vacancy_artifacts WHERE artifact_kind='candidate_response'"
        ).fetchone()["id"]
    )
    refused = _revise(state, vacancy_id, reply_id)
    assert refused.status_code == 422, refused.text
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_draft_versions").fetchone()["n"]
        == 1
    )


def test_a_vacated_shift_that_no_schedule_approval_published_is_refused(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, selection_id = _open_vacancy_with_selection(state)
    state.admin.execute(
        "UPDATE shifts SET schedule_confirmation_id=NULL, schedule_assignment_id=NULL "
        "WHERE staff_id=%s",
        (_STAFF_A,),
    )
    refused = _revise(state, vacancy_id, selection_id)
    assert refused.status_code == 422, refused.text
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_draft_versions").fetchone()["n"]
        == 1
    )


def test_a_new_reply_after_the_selection_means_the_selection_no_longer_stands(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    vacancy_id, selection_id = _open_vacancy_with_selection(state)
    again = state.client.post(
        f"/v1/vacancies/{vacancy_id}/responses/me",
        headers=_auth("staff-b"),
        json={"response": "available", "idempotency_key": f"f019:again:{uuid4()}"},
    )
    assert again.status_code == 201, again.text

    refused = _revise(state, vacancy_id, selection_id)

    assert refused.status_code == 409, refused.text
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_draft_versions").fetchone()["n"]
        == 1
    )
