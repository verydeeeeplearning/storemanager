"""Responsibility surface: role gate first, fixed conflict codes, no acceptor identity shown."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.manager_native_responsibilities import (
    ManagerNativeResponsibilities,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, PermissionDenied
from src.domain.interfaces.ports.manager_native_responsibility import (
    NativeResponsibilityReview,
    NativeResponsibilityView,
)
from src.infrastructure.api.feature_flags import required_plan40_flag
from src.infrastructure.api.manager_responsibilities import create_manager_responsibilities_router

TENANT, ACTOR, STORE, RID = (str(uuid4()) for _ in range(4))
HEADERS = {"Authorization": "Bearer verified", "Idempotency-Key": "stop-key-0001"}
NOW = datetime(2026, 10, 10, tzinfo=UTC)


def view(**changes):
    values = dict(
        responsibility_id=RID,
        store_id=STORE,
        feature_id="F06",
        state="active",
        phase="running",
        version=1,
        stop_epoch=0,
        starts_at=NOW,
        ends_at=NOW + timedelta(days=2),
        recurrence_seconds=3600,
        created_at=NOW,
        next_round_at=NOW + timedelta(hours=1),
    )
    values.update(changes)
    return NativeResponsibilityView(**values)


class FakeControls:
    def __init__(self, *, reviewed=False, stop_error=None):
        self.calls = []
        self._reviewed, self._stop_error = reviewed, stop_error

    def list(self, identity, *, store_id):
        self.calls.append(("list", store_id))
        return (view(),)

    def get(self, identity, responsibility_id, *, store_id):
        self.calls.append(("get", responsibility_id, store_id))
        if self._reviewed:
            return view(
                can_view_review=True,
                review=NativeResponsibilityReview("매시간 원가를 확인합니다.", ("fact:cost",)),
            )
        return view()

    def stop(self, identity, responsibility_id, **kwargs):
        self.calls.append(("stop", responsibility_id, kwargs))
        if self._stop_error is not None:
            raise self._stop_error
        return view(state="stopped", phase="stopped", version=2, stop_epoch=1, next_round_at=None)

    def resume(self, identity, responsibility_id, *, store_id):
        self.calls.append(("resume", responsibility_id, store_id))
        raise IllegalTransition("a responsibility cannot resume")


def client(*, role="owner", controls=None):
    controls = controls or FakeControls()
    identity = ProductIdentity(TENANT, ACTOR, role)
    app = FastAPI()
    app.include_router(
        create_manager_responsibilities_router(
            service=ManagerNativeResponsibilities(controls), identity_resolver=lambda _: identity
        )
    )
    return TestClient(app), controls


STOP_BODY = {"store_id": STORE, "expected_version": 1, "expected_stop_epoch": 0}


def test_list_and_get_return_the_shared_metadata_without_review_or_acceptor():
    api, _ = client(role="store_manager")
    listed = api.get("/v1/manager/responsibilities", params={"store_id": STORE}, headers=HEADERS)
    assert listed.status_code == 200
    assert listed.headers["cache-control"] == "private, no-store"
    item = listed.json()["items"][0]
    assert item["review"] is None and item["can_view_review"] is False
    assert not {"accepted_by", "acceptor", "snapshot_id"} & set(item)
    detail = api.get(
        f"/v1/manager/responsibilities/{RID}", params={"store_id": STORE}, headers=HEADERS
    )
    assert detail.status_code == 200 and detail.json()["review"] is None


def test_the_acceptors_detail_carries_the_review_text():
    api, _ = client(controls=FakeControls(reviewed=True))
    body = api.get(
        f"/v1/manager/responsibilities/{RID}", params={"store_id": STORE}, headers=HEADERS
    ).json()
    assert body["can_view_review"] is True
    assert body["review"] == {
        "work_summary": "매시간 원가를 확인합니다.",
        "completion_conditions": ["fact:cost"],
    }


@pytest.mark.security
def test_a_role_without_operations_scope_never_reaches_the_controls():
    api, controls = client(role="staff")
    assert (
        api.get(
            "/v1/manager/responsibilities", params={"store_id": STORE}, headers=HEADERS
        ).status_code
        == 403
    )
    assert (
        api.post(
            f"/v1/manager/responsibilities/{RID}/stop", json=STOP_BODY, headers=HEADERS
        ).status_code
        == 403
    )
    assert controls.calls == []


@pytest.mark.parametrize("role", ["owner", "hq_admin", "store_manager"])
def test_every_store_management_role_reaches_stop_with_the_observed_version(role):
    api, controls = client(role=role)
    response = api.post(f"/v1/manager/responsibilities/{RID}/stop", json=STOP_BODY, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["state"] == "stopped" and response.json()["next_round_at"] is None
    assert controls.calls == [
        (
            "stop",
            RID,
            dict(
                store_id=STORE,
                expected_version=1,
                expected_stop_epoch=0,
                idempotency_key="stop-key-0001",
            ),
        )
    ]


def test_a_stale_stop_is_a_fixed_409_and_a_foreign_store_is_a_403():
    api, _ = client(controls=FakeControls(stop_error=ManagerContractConflict("changed")))
    stale = api.post(f"/v1/manager/responsibilities/{RID}/stop", json=STOP_BODY, headers=HEADERS)
    assert (stale.status_code, stale.json()["detail"]) == (409, "responsibility_conflict")
    api, _ = client(controls=FakeControls(stop_error=PermissionDenied("scope")))
    foreign = api.post(f"/v1/manager/responsibilities/{RID}/stop", json=STOP_BODY, headers=HEADERS)
    assert (foreign.status_code, foreign.json()["detail"]) == (403, "forbidden")


@pytest.mark.parametrize(
    "body",
    [
        {**STOP_BODY, "actor_id": ACTOR},
        {**STOP_BODY, "expected_version": "1"},
        {"store_id": STORE, "expected_version": 1},
        {**STOP_BODY, "expected_stop_epoch": -1},
    ],
)
def test_forged_or_loosely_typed_stop_bodies_are_rejected_before_the_controls(body):
    api, controls = client()
    response = api.post(f"/v1/manager/responsibilities/{RID}/stop", json=body, headers=HEADERS)
    assert response.status_code == 422 and controls.calls == []


def test_resume_is_always_refused():
    api, controls = client()
    response = api.post(
        f"/v1/manager/responsibilities/{RID}/resume", params={"store_id": STORE}, headers=HEADERS
    )
    assert (response.status_code, response.json()["detail"]) == (
        409,
        "responsibility_cannot_resume",
    )
    assert controls.calls[-1][0] == "resume"


def test_the_whole_prefix_is_locked_by_the_conversation_feature_flag():
    assert (
        required_plan40_flag("GET", "/v1/manager/responsibilities") == "AGENT_MANAGER_CONVERSATION"
    )
    assert (
        required_plan40_flag("POST", f"/v1/manager/responsibilities/{RID}/stop")
        == "AGENT_MANAGER_CONVERSATION"
    )
