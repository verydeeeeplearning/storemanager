"""PLAN_66 IAM-01: actual app-role termination, authority races and invitation recovery.

The root integration runner owns PostgreSQL execution. No external directory is called.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from typing import Any, cast
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.infrastructure.api import control_plane
from src.infrastructure.api.control_plane import (
    MemberLifecycleConflict,
    PostgresControlPlaneService,
    create_control_plane_router,
)
from src.infrastructure.api.invitations import (
    InvitationReactivationConflict,
    PostgresInvitationAcceptanceService,
    PostgresStaffInvitationService,
)

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration


@pytest.fixture
def members(seed_tenants: Any, pg_admin: Any, app_conn_factory: Any) -> dict[str, Any]:
    second_store = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'Second store')",
        (second_store, DB_TENANT_A),
    )
    actors = {name: str(uuid4()) for name in ("owner", "owner2", "hq", "manager", "staff", "other")}
    grants = {
        "owner": (DB_TENANT_A, actors["owner"], None, "owner"),
        "owner2": (DB_TENANT_A, actors["owner2"], None, "owner"),
        "hq": (DB_TENANT_A, actors["hq"], None, "hq_admin"),
        "manager": (DB_TENANT_A, actors["manager"], DB_STORE_A, "store_manager"),
        "staff": (DB_TENANT_A, actors["staff"], DB_STORE_A, "staff"),
        "staff_second": (DB_TENANT_A, actors["staff"], second_store, "staff"),
        "staff_other_role": (DB_TENANT_A, actors["staff"], DB_STORE_A, "auditor"),
        "other": (DB_TENANT_B, actors["other"], DB_STORE_B, "staff"),
    }
    ids = {}
    for name, values in grants.items():
        ids[name] = str(uuid4())
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (ids[name], *values),
        )
    identities = {
        name: ProductIdentity(values[0], values[1], cast(Any, values[3]), values[2])
        for name, values in grants.items()
    }
    service = PostgresControlPlaneService(app_conn_factory)
    app = FastAPI()
    app.include_router(
        create_control_plane_router(identity_resolver=identities.__getitem__, service=service)
    )
    return {
        "ids": ids,
        "actors": actors,
        "grants": grants,
        "identities": identities,
        "service": service,
        "client": TestClient(app),
        "second_store": second_store,
    }


def _end(members: dict[str, Any], target: str, *, actor: str = "owner"):
    return members["client"].post(
        f"/v1/control/members/{members['ids'].get(target, target)}/end",
        headers={"Authorization": f"Bearer {actor}"},
        json={"reason": "End this store grant"},
    )


def _status(pg_admin: Any, membership_id: str) -> str:
    return str(
        pg_admin.execute(
            "SELECT status FROM tenant_memberships WHERE id=%s", (membership_id,)
        ).fetchone()["status"]
    )


def test_end_revokes_duplicate_grant_but_preserves_other_store_and_role(members, pg_admin):
    duplicate = str(uuid4())
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,%s,'active')",
        (duplicate, *members["grants"]["staff"]),
    )
    response = _end(members, "staff", actor="manager")
    assert response.status_code == 200, response.text
    assert response.json()["affected_memberships"] == 2
    assert _status(pg_admin, members["ids"]["staff"]) == _status(pg_admin, duplicate) == "inactive"
    assert _status(pg_admin, members["ids"]["staff_second"]) == "active"
    assert _status(pg_admin, members["ids"]["staff_other_role"]) == "active"
    # The same old staff identity now has only its other-store staff grant.
    grants = members["client"].get(
        "/v1/control/memberships", headers={"Authorization": "Bearer staff"}
    )
    assert grants.status_code == 200
    assert [row["store_id"] for row in grants.json()["items"]] == [members["second_store"]]
    assert _end(members, "staff", actor="manager").json()["changed"] is False
    events = pg_admin.execute(
        "SELECT target,diff_ref FROM audit_log WHERE tenant_id=%s AND action='membership.ended'",
        (DB_TENANT_A,),
    ).fetchall()
    assert {row["target"] for row in events} == {members["ids"]["staff"], duplicate}
    assert all(json.loads(row["diff_ref"])["reason"] == "End this store grant" for row in events)


@pytest.mark.parametrize(
    "actor,target,expected",
    [
        ("manager", "staff_second", 403),
        ("manager", "hq", 403),
        ("manager", "owner", 403),
        ("hq", "owner", 403),
        ("staff", "manager", 403),
        ("staff_other_role", "manager", 403),
        ("owner", "other", 404),
    ],
)
def test_end_rejects_outside_role_and_tenant_authority(members, pg_admin, actor, target, expected):
    response = _end(members, target, actor=actor)
    assert response.status_code == expected, response.text
    assert _status(pg_admin, members["ids"][target]) == "active"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM audit_log WHERE action='membership.ended'"
        ).fetchone()["n"]
        == 0
    )


def test_owner_null_scope_can_end_second_store_grant(members, pg_admin):
    assert _end(members, "staff_second").status_code == 200
    assert _status(pg_admin, members["ids"]["staff"]) == "active"
    assert _status(pg_admin, members["ids"]["staff_second"]) == "inactive"


def test_last_owner_is_a_person_not_duplicate_legacy_store_rows(members, pg_admin):
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='inactive' WHERE id=%s",
        (members["ids"]["owner2"],),
    )
    for store in (None, DB_STORE_A):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'owner','active')",
            (str(uuid4()), DB_TENANT_A, members["actors"]["owner"], store),
        )
    response = _end(members, "owner")
    assert response.status_code == 409 and response.json()["detail"] == "last_tenant_owner"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM tenant_memberships WHERE tenant_id=%s "
            "AND user_id=%s AND role='owner' AND status='active'",
            (DB_TENANT_A, members["actors"]["owner"]),
        ).fetchone()["n"]
        == 3
    )


def test_concurrent_owner_terminations_cannot_remove_both_people(members, pg_admin):
    barrier = Barrier(2)

    def terminate(name):
        barrier.wait(timeout=10)
        try:
            members["service"].end_membership(
                members["identities"][name], members["ids"][name], reason="Self departure"
            )
            return "ended"
        except MemberLifecycleConflict:
            return "protected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(terminate, name) for name in ("owner", "owner2")]
        results = [future.result(timeout=15) for future in futures]
    assert sorted(results) == ["ended", "protected"]
    assert (
        pg_admin.execute(
            "SELECT count(DISTINCT user_id) AS n FROM tenant_memberships "
            "WHERE tenant_id=%s AND role='owner' AND status='active'",
            (DB_TENANT_A,),
        ).fetchone()["n"]
        == 1
    )


def test_audit_failure_rolls_back_termination(members, pg_admin, monkeypatch):
    def fail():
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(control_plane, "uuid4", fail)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        members["service"].end_membership(
            members["identities"]["owner"], members["ids"]["staff"], reason="Termination"
        )
    assert _status(pg_admin, members["ids"]["staff"]) == "active"


def _issue(service, members):
    return service.issue(
        members["identities"]["owner"],
        store_id=DB_STORE_A,
        role="staff",
        invitee_label="Employee",
        ttl_days=7,
    ).token


def _accept(service, members, token):
    return service.accept(
        UserScopeIdentity(actor_id=members["actors"]["staff"], subject=members["actors"]["staff"]),
        token,
        name="Employee",
        self_consent_ref="consent:test",
        birth_date=date(1990, 1, 1),
        hire_date=date(2020, 1, 1),
    )


def test_old_unused_invitation_stays_invalid_but_explicit_new_invitation_restores_grant(
    members,
    pg_admin,
    app_conn_factory,
    admin_conn_factory,
):
    issuer = PostgresStaffInvitationService(app_conn_factory)
    directory = MagicMock()
    acceptance = PostgresInvitationAcceptanceService(admin_conn_factory, auth_directory=directory)
    old_token = _issue(issuer, members)
    assert _end(members, "staff").status_code == 200
    with pytest.raises(InvitationReactivationConflict):
        _accept(acceptance, members, old_token)
    assert _status(pg_admin, members["ids"]["staff"]) == "inactive"
    directory.assign_tenant.assert_not_called()
    new_token = _issue(issuer, members)
    _accept(acceptance, members, new_token)
    assert _status(pg_admin, members["ids"]["staff"]) == "active"
    with pytest.raises(InvitationReactivationConflict):
        _accept(acceptance, members, old_token)
    assert directory.assign_tenant.call_count == 1


def test_acceptance_racing_termination_cannot_leave_revoked_grant_active(
    members,
    pg_admin,
    app_conn_factory,
    admin_conn_factory,
):
    token = _issue(PostgresStaffInvitationService(app_conn_factory), members)
    acceptance = PostgresInvitationAcceptanceService(admin_conn_factory, auth_directory=MagicMock())
    barrier = Barrier(2)

    def accepting():
        barrier.wait(timeout=10)
        try:
            _accept(acceptance, members, token)
            return "accepted_before_end"
        except InvitationReactivationConflict:
            return "refused_after_end"

    def ending():
        barrier.wait(timeout=10)
        return members["service"].end_membership(
            members["identities"]["owner"], members["ids"]["staff"], reason="Race termination"
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        accepted = pool.submit(accepting)
        ended = pool.submit(ending)
        assert accepted.result(timeout=15) in {"accepted_before_end", "refused_after_end"}
        assert ended.result(timeout=15)["changed"] is True
    assert _status(pg_admin, members["ids"]["staff"]) == "inactive"
