"""점주가 현재 공개된 근무표의 직원 확인 현황을 읽는다 (P71-F022 · F018).

직원 확인 영수증은 직원 본인만 읽을 수 있어서, 공개한 근무표가 직원에게 공유됐는지 점주 쪽에서는
확인할 수 없었다. 이 파일은 점주 조회가 현재 공개본의 영수증만 세는지, 읽는 호출이 아무것도 쓰지
않는지, 직원과 다른 매장·테넌트가 읽을 수 없는지를 확인한다.
"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.api.main import create_app
from src.infrastructure.composition.parts import build_schedule_service

from test.conftest import _APP_DSN, DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_schedule_api_pg import _STAFF_A, _auth
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_confirmed_revision_pg import (
    _approve_revision,
    _draft,
    _prepare,
    _worker,
)
from test.integration.test_schedule_participant_acknowledgement_pg import (
    _ack,
    _body,
    _published,
    _rows,
    _target,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]


def _with_manager(state, monkeypatch):
    """A client whose identities include a real owner (membership row) of the store."""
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
    }
    monkeypatch.setenv("DATABASE_URL", _APP_DSN)
    service = build_schedule_service()
    assert service is not None
    state.manager = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            schedule_service=service,
        )
    )
    state.owner_identity = identities["manager"]
    return state


def _status(state, cycle_id: str, token: str = "manager"):
    return state.manager.get(
        f"/v1/schedules/cycles/{cycle_id}/acknowledgements", headers=_auth(token)
    )


def test_the_manager_sees_pending_recipients_then_the_acknowledged_one(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _with_manager(_published(schedule_client, app_conn_factory, monkeypatch), monkeypatch)
    target = _target(state)
    cycle_id = target["cycle_id"]

    before = _status(state, cycle_id)
    assert before.status_code == 200, before.text
    body = before.json()
    assert body["confirmation_id"] == target["confirmation_id"]
    assert body["draft_version"] == target["draft_version"]
    assert body["acknowledged_count"] == 0
    assert body["pending_count"] == len(body["recipients"]) >= 1
    assert all(row["acknowledged"] is False for row in body["recipients"])
    assert _STAFF_A in {row["staff_id"] for row in body["recipients"]}

    assert _ack(state, target).status_code == 200
    after = _status(state, cycle_id).json()
    assert after["acknowledged_count"] == 1
    assert after["pending_count"] == len(after["recipients"]) - 1
    mine = next(row for row in after["recipients"] if row["staff_id"] == _STAFF_A)
    assert mine["acknowledged"] is True and mine["acknowledged_at"] is not None
    assert all(row["acknowledged"] is False for row in after["recipients"] if row is not mine)


def test_reading_the_status_writes_nothing(schedule_client, app_conn_factory, monkeypatch):
    state = _with_manager(_published(schedule_client, app_conn_factory, monkeypatch), monkeypatch)
    cycle_id = _target(state)["cycle_id"]
    before = _rows(state)
    assert _status(state, cycle_id).status_code == 200
    assert _status(state, cycle_id).status_code == 200
    assert _rows(state) == before == []


def test_a_staff_member_cannot_read_the_status(schedule_client, app_conn_factory, monkeypatch):
    state = _with_manager(_published(schedule_client, app_conn_factory, monkeypatch), monkeypatch)
    cycle_id = _target(state)["cycle_id"]
    assert _status(state, cycle_id, token="staff-a").status_code == 403


def test_a_manager_of_another_tenant_cannot_read_it(schedule_client, app_conn_factory, monkeypatch):
    state = _with_manager(_published(schedule_client, app_conn_factory, monkeypatch), monkeypatch)
    cycle_id = _target(state)["cycle_id"]
    stranger = ProductIdentity(DB_TENANT_B, "other-owner", "owner", DB_STORE_B)
    with pytest.raises((PermissionDenied, InvalidValue)):
        state.receipts.status_for_manager(stranger, cycle_id=cycle_id)
    other_store_manager = ProductIdentity(DB_TENANT_A, "other-manager", "store_manager", DB_STORE_B)
    with pytest.raises((PermissionDenied, InvalidValue)):
        state.receipts.status_for_manager(other_store_manager, cycle_id=cycle_id)
    assert DB_STORE_A != DB_STORE_B


def test_a_receipt_of_an_older_version_does_not_count_for_the_new_publication(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _with_manager(_published(schedule_client, app_conn_factory, monkeypatch), monkeypatch)
    original = _target(state)
    assert _ack(state, original).status_code == 200
    cycle_id = original["cycle_id"]
    assert _status(state, cycle_id).json()["acknowledged_count"] == 1

    revision = _prepare(state, _draft(state))
    _approve_revision(revision)
    assert _worker(app_conn_factory).dispatch(state.scope, worker_id="ack-status-revision") == 2

    latest = _target(state)
    assert latest["confirmation_id"] != original["confirmation_id"]
    current = _status(state, cycle_id).json()
    assert current["confirmation_id"] == latest["confirmation_id"]
    assert current["draft_version"] == original["draft_version"] + 1
    assert current["acknowledged_count"] == 0, "the old receipt must not confirm the new version"
    assert current["pending_count"] == len(current["recipients"])

    assert _ack(state, latest, body=_body(latest, key="status-new-version")).status_code == 200
    assert _status(state, cycle_id).json()["acknowledged_count"] == 1
