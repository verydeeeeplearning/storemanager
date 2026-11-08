"""매장 필요 인원을 서버가 보관하고 초안의 부족 구간을 서버가 판단한다 (P71-F018).

초안의 부족 구간은 요청 본문 값을 그대로 저장했다. 필요 인원 2명인 시간에 1명만 배정한 초안도
빈 목록을 보내면 승인 준비 상태가 됐다. 점주가 요일별 필요 인원을 입력하면 서버가 그 값으로 부족
구간을 계산해 숨길 수 없게 한다. 필요 인원을 입력하지 않은 매장은 기존 동작을 유지한다.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from test.conftest import DB_STORE_A
from test.integration.test_schedule_api_pg import (
    _STAFF_A,
    _STAFF_B,
    _auth,
    _create_cycle,
)
from test.integration.test_schedule_api_pg import schedule_client as schedule_client

pytestmark = pytest.mark.integration

KST = timezone(timedelta(hours=9))
# 2026-07-13 is a Monday.
LUNCH = {"weekday": 1, "start_minute": 10 * 60, "end_minute": 14 * 60, "required": 2}


def _demand(
    client, *, expected_version=0, slots=None, key="demand-1", token="manager", store=DB_STORE_A
):
    return client.put(
        "/v1/schedules/staffing-demand",
        headers=_auth(token),
        json={
            "store_id": store,
            "expected_version": expected_version,
            "slots": [LUNCH] if slots is None else slots,
            "idempotency_key": key,
        },
    )


def _assignment(assignment_id: str, staff: str, start_hour: int, end_hour: int) -> dict:
    return {
        "assignment_id": assignment_id,
        "staff_id": staff,
        "start_at": datetime(2026, 7, 13, start_hour, tzinfo=KST).isoformat(),
        "end_at": datetime(2026, 7, 13, end_hour, tzinfo=KST).isoformat(),
        # 근로기준법 휴게: 4시간이면 30분, 8시간 이상이면 60분.
        "break_minutes": 60 if end_hour - start_hour >= 8 else 30,
        "availability_basis": "manager_attestation",
        "availability_ref": "manager-attestation:test",
    }


def _draft(client, cycle_id, assignments, *, key="draft-1", uncovered=None):
    return client.post(
        f"/v1/schedules/cycles/{cycle_id}/drafts",
        headers=_auth("manager"),
        json={
            "expected_version": 0,
            "assignments": assignments,
            "uncovered_slots": uncovered or [],
            "soft_tradeoffs": [],
            "ruleset_version": "labor-rules:test-v1",
            "idempotency_key": key,
        },
    )


def test_the_manager_saves_versions_and_reads_the_current_demand(schedule_client):
    client, _ = schedule_client
    first = _demand(client)
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 1 and first.json()["slots"] == [LUNCH]

    stale = _demand(client, expected_version=0, key="demand-stale")
    assert stale.status_code == 409, stale.text
    second = _demand(client, expected_version=1, key="demand-2", slots=[{**LUNCH, "required": 3}])
    assert second.status_code == 200 and second.json()["version"] == 2

    current = client.get(
        "/v1/schedules/staffing-demand", headers=_auth("manager"), params={"store_id": DB_STORE_A}
    )
    assert current.status_code == 200, current.text
    assert current.json()["version"] == 2 and current.json()["slots"][0]["required"] == 3


def test_the_same_key_replays_and_a_changed_payload_is_a_conflict(schedule_client):
    client, _ = schedule_client
    assert _demand(client).status_code == 200
    replay = _demand(client)
    assert replay.status_code == 200 and replay.json()["version"] == 1
    changed = _demand(client, slots=[{**LUNCH, "required": 5}])
    assert changed.status_code == 409, changed.text


def test_only_managers_of_the_store_can_write_and_invalid_slots_are_refused(schedule_client):
    client, _ = schedule_client
    assert _demand(client, token="staff-a").status_code == 403
    assert _demand(client, token="manager-a2").status_code == 403
    overlap = [LUNCH, {**LUNCH, "start_minute": 12 * 60, "end_minute": 15 * 60}]
    assert _demand(client, slots=overlap, key="overlap").status_code == 422
    assert _demand(client, slots=[], key="empty").status_code == 422
    assert _demand(client, slots=[{**LUNCH, "required": 0}], key="zero").status_code == 422


def test_a_draft_with_too_few_people_cannot_hide_the_shortfall(schedule_client):
    client, _ = schedule_client
    assert _demand(client).status_code == 200
    cycle_id = _create_cycle(client)

    created = _draft(client, cycle_id, [_assignment("only-a", _STAFF_A, 9, 18)])

    assert created.status_code == 201, created.text
    draft = created.json()
    assert draft["approval_ready"] is False
    assert "uncovered_slots" in draft["blocking_inputs"]
    (slot,) = draft["uncovered_slots"]
    assert slot["shortfall"] == 1
    assert slot["start_at"].startswith("2026-07-13T10:00:00") and slot["end_at"].startswith(
        "2026-07-13T14:00:00"
    )


def test_a_draft_that_meets_the_demand_is_ready(schedule_client):
    client, _ = schedule_client
    assert _demand(client).status_code == 200
    cycle_id = _create_cycle(client)

    created = _draft(
        client,
        cycle_id,
        [_assignment("a", _STAFF_A, 9, 18), _assignment("b", _STAFF_B, 10, 14)],
    )

    assert created.status_code == 201, created.text
    draft = created.json()
    assert draft["uncovered_slots"] == []
    assert draft["approval_ready"] is True, draft["blocking_inputs"]


def test_a_store_without_demand_keeps_the_previous_behaviour(schedule_client):
    client, _ = schedule_client
    cycle_id = _create_cycle(client)
    created = _draft(client, cycle_id, [_assignment("a", _STAFF_A, 9, 18)])
    assert created.status_code == 201, created.text
    assert created.json()["approval_ready"] is True


def test_a_shortfall_reported_by_the_client_is_kept_next_to_the_server_one(schedule_client):
    client, _ = schedule_client
    assert _demand(client).status_code == 200
    cycle_id = _create_cycle(client)
    extra = {
        "start_at": datetime(2026, 7, 14, 10, tzinfo=KST).isoformat(),
        "end_at": datetime(2026, 7, 14, 12, tzinfo=KST).isoformat(),
        "shortfall": 1,
    }
    created = _draft(
        client,
        cycle_id,
        [_assignment("a", _STAFF_A, 9, 18), _assignment("b", _STAFF_B, 10, 14)],
        uncovered=[extra],
    )
    assert created.status_code == 201, created.text
    draft = created.json()
    assert draft["approval_ready"] is False
    assert len(draft["uncovered_slots"]) == 1


def test_replaying_a_draft_after_the_demand_changed_returns_the_same_draft(schedule_client):
    client, _ = schedule_client
    assert _demand(client).status_code == 200
    cycle_id = _create_cycle(client)
    assignments = [_assignment("only-a", _STAFF_A, 9, 18)]
    first = _draft(client, cycle_id, assignments)
    assert first.status_code == 201, first.text
    changed = _demand(client, expected_version=1, key="demand-2", slots=[{**LUNCH, "required": 4}])
    assert changed.status_code == 200

    again = _draft(client, cycle_id, assignments)

    assert again.status_code in {200, 201}, again.text
    assert again.json()["id"] == first.json()["id"]
    assert again.json()["uncovered_slots"] == first.json()["uncovered_slots"]


def test_the_draft_hash_binds_the_shortfall_the_server_judged(schedule_client):
    client, _ = schedule_client
    assert _demand(client).status_code == 200
    cycle_id = _create_cycle(client)
    assignments = [_assignment("only-a", _STAFF_A, 9, 18)]
    first = _draft(client, cycle_id, assignments, key="draft-1")
    assert first.status_code == 201, first.text
    more = _demand(client, expected_version=1, key="demand-2", slots=[{**LUNCH, "required": 3}])
    assert more.status_code == 200

    second = client.post(
        f"/v1/schedules/cycles/{cycle_id}/drafts",
        headers=_auth("manager"),
        json={
            "expected_version": 1,
            "assignments": assignments,
            "uncovered_slots": [],
            "soft_tradeoffs": [],
            "ruleset_version": "labor-rules:test-v1",
            "idempotency_key": "draft-2",
        },
    )

    assert second.status_code == 201, second.text
    assert second.json()["uncovered_slots"][0]["shortfall"] == 2
    assert second.json()["payload_hash"] != first.json()["payload_hash"]
