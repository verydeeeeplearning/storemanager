"""Morning check surface: managers read it, only an owner or head office sets it (D2-10)."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.manager_morning_check import ManagerMorningCheck
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_morning_check import (
    MORNING_BUDGET_SYSTEM_CEILING_KRW,
    MorningCheckInvalid,
    MorningCheckNotSetUp,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, PermissionDenied
from src.domain.interfaces.ports.manager_morning_check import MorningCheckView, MorningLastCheck
from src.infrastructure.api.feature_flags import required_plan40_flag
from src.infrastructure.api.manager_morning_check import create_manager_morning_check_router

TENANT, ACTOR, STORE = (str(uuid4()) for _ in range(3))
HEADERS = {"Authorization": "Bearer verified", "Idempotency-Key": "morning-key-01"}
TURN_ON = {
    "store_id": STORE,
    "enabled": True,
    "check_time": "09:30",
    "monthly_budget_krw": 30000,
    "basis_confirmed": True,
    "expected_version": 0,
    "expected_epoch": 0,
}
TURN_OFF = {"store_id": STORE, "enabled": False, "expected_version": 2, "expected_epoch": 1}
VIEW_KEYS = {
    "store_id",
    "configured",
    "state",
    "version",
    "epoch",
    "check_time",
    "next_check_time",
    "next_check_from",
    "starts_on",
    "monthly_budget_krw",
    "spent_krw",
    "last_check",
    "changed_at",
    "changed_by_role",
    "changed_by_self",
    "basis_confirmed_at",
    "basis_confirmed_role",
    "basis_confirmed_by_self",
    "can_change",
    "feature_available",
    "limits",
}


def view(**changes):
    values = dict(
        store_id=STORE,
        configured=True,
        state="on",
        version=2,
        epoch=1,
        check_time="09:30",
        next_check_time=None,
        next_check_from=None,
        starts_on=None,
        monthly_budget_krw=30000,
        spent_krw=0,
        last_check=None,
        changed_at=datetime(2026, 10, 10, tzinfo=UTC),
        changed_by_role="owner",
        changed_by_self=True,
        basis_confirmed_at=datetime(2026, 10, 9, tzinfo=UTC),
        basis_confirmed_role="owner",
        basis_confirmed_by_self=True,
    )
    values.update(changes)
    return MorningCheckView(**values)


class FakePort:
    def __init__(self, *, error=None, result=None):
        self.calls, self._error, self._result = [], error, result

    def read(self, identity, *, store_id):
        self.calls.append(("read", store_id))
        if self._error is MorningCheckNotSetUp:
            raise MorningCheckNotSetUp("not saved")
        return self._result or view(last_check=MorningLastCheck(date(2026, 10, 10), "opened"))

    def change(self, identity, **kwargs):
        self.calls.append(("change", kwargs))
        if self._error is not None:
            raise self._error
        return self._result or view(state="off", version=3, epoch=2)


def client(*, role="owner", port=None, configured=True, feature=True):
    port = port or FakePort()
    identity = ProductIdentity(TENANT, ACTOR, role)
    app = FastAPI()
    app.include_router(
        create_manager_morning_check_router(
            service=ManagerMorningCheck(port, feature_available=feature) if configured else None,
            identity_resolver=lambda _: identity,
        )
    )
    return TestClient(app), port


def read(api):
    return api.get("/v1/manager/morning-check", params={"store_id": STORE}, headers=HEADERS)


def save(api, body):
    return api.post("/v1/manager/morning-check", json=body, headers=HEADERS)


def test_a_store_manager_reads_the_state_with_a_fixed_shape_and_cannot_change_it():
    api, port = client(role="store_manager")
    response = read(api)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()
    assert set(body) == VIEW_KEYS
    assert body["can_change"] is False and body["last_check"]["outcome"] == "opened"
    assert port.calls == [("read", STORE)]


def test_the_view_tells_the_screen_the_ranges_it_may_offer():
    api, _ = client()
    limits = read(api).json()["limits"]
    assert limits == {
        "earliest_time": "05:00",
        "latest_time": "11:30",
        "step_minutes": 30,
        "max_monthly_budget_krw": MORNING_BUDGET_SYSTEM_CEILING_KRW,
    }


def test_an_owner_sees_that_the_setting_can_be_changed_and_whether_the_feature_is_provided():
    api, _ = client(role="owner")
    body = read(api).json()
    assert body["can_change"] is True and body["feature_available"] is True
    off_api, _ = client(role="owner", feature=False)
    assert read(off_api).json()["feature_available"] is False


def test_a_store_that_never_saved_a_setting_reads_as_off_and_not_configured():
    blank = view(
        configured=False,
        state="off",
        version=0,
        epoch=0,
        check_time=None,
        monthly_budget_krw=None,
        changed_at=None,
        changed_by_role=None,
        changed_by_self=False,
        basis_confirmed_at=None,
        basis_confirmed_role=None,
        basis_confirmed_by_self=False,
    )
    api, _ = client(port=FakePort(result=blank))
    body = read(api).json()
    assert body["configured"] is False and body["state"] == "off" and body["version"] == 0
    assert body["monthly_budget_krw"] is None and body["check_time"] is None


@pytest.mark.security
def test_a_role_without_operations_scope_never_reaches_the_port():
    api, port = client(role="staff")
    assert read(api).status_code == 403
    assert save(api, TURN_ON).status_code == 403
    assert port.calls == []


@pytest.mark.security
def test_a_store_manager_cannot_change_it_and_the_port_is_not_called():
    api, port = client(role="store_manager")
    assert save(api, TURN_ON).status_code == 403
    assert save(api, TURN_OFF).status_code == 403
    assert port.calls == []


@pytest.mark.parametrize("role", ["owner", "hq_admin"])
def test_owner_and_head_office_turn_it_on_with_every_fact_the_server_needs(role):
    api, port = client(role=role)
    response = save(api, TURN_ON)
    assert response.status_code == 200
    [(name, kwargs)] = port.calls
    assert name == "change"
    assert kwargs == dict(
        store_id=STORE,
        enabled=True,
        check_minute=570,
        monthly_budget_krw=30000,
        basis_confirmed=True,
        expected_version=0,
        expected_epoch=0,
        idempotency_key="morning-key-01",
    )


def test_turning_it_off_needs_no_time_limit_or_confirmation():
    api, port = client()
    assert save(api, TURN_OFF).status_code == 200
    [(_, kwargs)] = port.calls
    assert kwargs["enabled"] is False and kwargs["check_minute"] is None
    assert kwargs["monthly_budget_krw"] is None and kwargs["basis_confirmed"] is False


def test_when_the_feature_is_not_provided_the_owner_can_turn_it_off_but_not_on():
    api, port = client(feature=False)
    blocked = save(api, TURN_ON)
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "morning_check_feature_unavailable"
    assert port.calls == []
    assert save(api, TURN_OFF).status_code == 200
    assert [name for name, _ in port.calls] == ["change"]


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (ManagerContractConflict("changed"), 409, "morning_check_conflict"),
        (IllegalTransition("already off"), 409, "morning_check_conflict"),
        (PermissionDenied("no"), 403, "forbidden"),
        (MorningCheckNotSetUp("none"), 404, "morning_check_not_set_up"),
        (
            MorningCheckInvalid("morning_check_budget_required", "limit"),
            422,
            "morning_check_budget_required",
        ),
        (
            MorningCheckInvalid("morning_check_basis_required", "basis"),
            422,
            "morning_check_basis_required",
        ),
        (
            MorningCheckInvalid("morning_check_time_required", "time"),
            422,
            "morning_check_time_required",
        ),
    ],
)
def test_domain_errors_become_fixed_codes(error, status, code):
    api, _ = client(port=FakePort(error=error))
    response = save(api, TURN_ON)
    assert response.status_code == status and response.json()["detail"] == code


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({**TURN_ON, "check_time": "09:15"}, "morning_check_time_invalid"),
        ({**TURN_ON, "check_time": "04:30"}, "morning_check_time_invalid"),
        ({**TURN_ON, "check_time": "9:30"}, "morning_check_time_invalid"),
    ],
)
def test_a_check_time_outside_the_allowed_range_is_refused_before_the_port(body, code):
    api, port = client()
    response = save(api, body)
    assert response.status_code == 422 and response.json()["detail"] == code
    assert port.calls == []


@pytest.mark.parametrize(
    "body",
    [
        {**TURN_ON, "extra": 1},
        {**TURN_ON, "expected_version": -1},
        {**TURN_ON, "expected_epoch": -1},
        {**TURN_ON, "enabled": "yes"},
        {**TURN_ON, "basis_confirmed": "true"},
        {**TURN_ON, "basis_confirmed": 1},
        {**TURN_ON, "monthly_budget_krw": True},
        {**TURN_ON, "monthly_budget_krw": "30000"},
        {**TURN_ON, "monthly_budget_krw": 1.5},
        {**TURN_ON, "check_time": "09:30:00000"},
        {**TURN_ON, "check_time": 930},
        {"store_id": STORE},
    ],
)
def test_a_malformed_body_is_rejected_before_the_port(body):
    api, port = client()
    assert save(api, body).status_code == 422
    assert port.calls == []


def test_a_missing_row_is_addressed_by_version_zero_so_the_first_save_is_allowed():
    api, port = client()
    assert save(api, {**TURN_ON, "expected_version": 0, "expected_epoch": 0}).status_code == 200
    assert port.calls[0][1]["expected_version"] == 0


def test_the_idempotency_key_is_required_and_unknown_query_keys_are_refused():
    api, port = client()
    headers = {"Authorization": "Bearer verified"}
    assert api.post("/v1/manager/morning-check", json=TURN_OFF, headers=headers).status_code == 422
    unknown = api.get(
        "/v1/manager/morning-check", params={"store_id": STORE, "x": "1"}, headers=HEADERS
    )
    assert unknown.status_code == 422
    assert port.calls == []


def test_an_unconfigured_surface_is_unavailable_not_empty():
    api, _ = client(configured=False)
    response = read(api)
    assert response.status_code == 503
    assert response.json()["detail"] == "morning_check_not_configured"


def test_the_route_is_gated_by_the_same_manager_flag_as_responsibilities():
    flag = required_plan40_flag("GET", "/v1/manager/morning-check")
    assert flag is not None and flag == required_plan40_flag("GET", "/v1/manager/responsibilities")
