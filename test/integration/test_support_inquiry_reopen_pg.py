"""P71-F058: 닫힌 문의를 문의 작성자가 다시 열 수 있다.

도메인은 CLOSED→REOPENED→ASSIGNED를 허용했지만 REOPENED로 가는 API가 없었다. 닫은 뒤에도
문제가 남은 고객에게는 새 문의를 만들라고 하는 길밖에 없어 처음 맥락이 끊겼다. 다시 열기는 작성자만
할 수 있고, 이유를 메시지로 남기며, 이전 해결 시각은 비운다(이력은 사건 기록에 남는다).
"""

# ruff: noqa: F811
from __future__ import annotations

import pytest

from test.conftest import DB_STORE_A
from test.integration.test_support_inquiry_lifecycle_pg import _auth, _seed, client  # noqa: F401

pytestmark = pytest.mark.integration


def _post(client, path: str, token: str, body: dict):
    return client.post(f"{path}?storeId={DB_STORE_A}", headers=_auth(token), json=body)


def _closed_case(client) -> dict:
    created = client.post(
        "/v1/inquiries",
        headers=_auth("staff"),
        json={
            "storeId": DB_STORE_A,
            "subject": "근태 정정",
            "message": "어제 퇴근 기록을 확인해 주세요.",
            "idempotencyKey": "reopen-intake",
        },
    )
    assert created.status_code == 201, created.text
    case = created.json()["item"]["id"]
    steps = (
        ("assign", "manager", {"expectedVersion": 1}),
        ("reply", "manager", {"expectedVersion": 2, "message": "정정했습니다."}),
        ("confirm", "staff", {"expectedVersion": 3}),
        ("close", "manager", {"expectedVersion": 4}),
    )
    item = created.json()["item"]
    for name, who, body in steps:
        response = _post(
            client,
            f"/v1/inquiries/{case}/{name}",
            who,
            {**body, "idempotencyKey": f"reopen-{name}"},
        )
        assert response.status_code == 200, (name, response.text)
        item = response.json()["item"]
    assert item["status"] == "closed" and item["closed_at"] is not None
    return item


def _reopen(
    client,
    case: str,
    *,
    version: int,
    token="staff",
    message="아직 해결되지 않았습니다.",
    key="reopen-1",
):
    return _post(
        client,
        f"/v1/inquiries/{case}/reopen",
        token,
        {"expectedVersion": version, "message": message, "idempotencyKey": key},
    )


def test_the_sender_reopens_a_closed_case_with_a_reason_and_staff_continue_it(client):
    closed = _closed_case(client)
    case = closed["id"]

    reopened = _reopen(client, case, version=closed["version"])

    assert reopened.status_code == 200, reopened.text
    item = reopened.json()["item"]
    assert item["status"] == "reopened"
    assert item["version"] == closed["version"] + 1
    assert item["messages"][-1]["body"] == "아직 해결되지 않았습니다."
    assert item["messages"][-1]["actor_id"] == "support-staff"
    # 이전 해결 시각은 비운다. 닫힘으로 읽히면 담당자 목록에서 빠진다.
    assert item["closed_at"] is None and item["customer_confirmed_at"] is None
    assert item["answered_at"] is None

    # 담당자는 다시 배정하고 답하고, 작성자가 확인한 뒤 닫는다.
    version = item["version"]
    for name, who, body in (
        ("assign", "manager", {}),
        ("reply", "manager", {"message": "다시 확인해 정정했습니다."}),
        ("confirm", "staff", {}),
        ("close", "manager", {}),
    ):
        response = _post(
            client,
            f"/v1/inquiries/{case}/{name}",
            who,
            {**body, "expectedVersion": version, "idempotencyKey": f"second-{name}"},
        )
        assert response.status_code == 200, (name, response.text)
        version = response.json()["item"]["version"]
    assert response.json()["item"]["status"] == "closed"
    assert response.json()["item"]["closed_at"] is not None


def test_replaying_the_reopen_neither_repeats_the_message_nor_moves_the_version(client):
    closed = _closed_case(client)
    first = _reopen(client, closed["id"], version=closed["version"])
    again = _reopen(client, closed["id"], version=closed["version"])

    assert again.status_code == 200, again.text
    assert again.json()["item"]["version"] == first.json()["item"]["version"]
    bodies = [m["body"] for m in again.json()["item"]["messages"]]
    assert bodies.count("아직 해결되지 않았습니다.") == 1


def test_a_changed_request_under_the_same_key_is_a_conflict(client):
    closed = _closed_case(client)
    _reopen(client, closed["id"], version=closed["version"])
    changed = _reopen(client, closed["id"], version=closed["version"], message="다른 내용입니다.")
    assert changed.status_code == 409, changed.text


@pytest.mark.parametrize("token", ["manager", "hq"])
def test_the_recipient_cannot_reopen_on_the_senders_behalf(client, token):
    closed = _closed_case(client)
    response = _reopen(client, closed["id"], version=closed["version"], token=token)
    assert response.status_code == 403, response.text


def test_another_tenant_cannot_reopen(client):
    closed = _closed_case(client)
    response = _reopen(client, closed["id"], version=closed["version"], token="tenant-b")
    assert response.status_code in {403, 404}, response.text


def test_only_a_closed_case_can_be_reopened(client):
    created = client.post(
        "/v1/inquiries",
        headers=_auth("staff"),
        json={
            "storeId": DB_STORE_A,
            "subject": "문의",
            "message": "아직 접수 상태입니다.",
            "idempotencyKey": "reopen-early",
        },
    )
    item = created.json()["item"]
    response = _reopen(client, item["id"], version=item["version"])
    assert response.status_code == 409, response.text


def test_a_stale_version_is_a_conflict(client):
    closed = _closed_case(client)
    response = _reopen(client, closed["id"], version=closed["version"] - 1)
    assert response.status_code == 409, response.text


@pytest.mark.parametrize("message", ["", "   "])
def test_a_reason_is_required(client, message):
    closed = _closed_case(client)
    response = _reopen(client, closed["id"], version=closed["version"], message=message)
    assert response.status_code == 422, response.text
