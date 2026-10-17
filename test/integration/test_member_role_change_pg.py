"""PLAN_66 IAM-01: real role replacement, retained invitations and lifecycle races.

The root runner owns sequential PostgreSQL execution. Identity directory calls are fake.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.api import control_plane
from src.infrastructure.api.control_plane import MemberLifecycleConflict
from src.infrastructure.api.invitations import (
    InvitationReactivationConflict,
    PostgresInvitationAcceptanceService,
    PostgresStaffInvitationService,
)
from src.infrastructure.api.product_approvals import PostgresProductApprovalService

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration import test_member_lifecycle_pg as lifecycle

pytestmark = pytest.mark.integration
members = lifecycle.members


@pytest.fixture
def stores(app_conn_factory):
    """The product store list behind `GET /v1/stores`.

    PLAN70 R2 (ab7a4287) removed the duplicate `PostgresControlPlaneService.list_stores`
    route; the web store switcher reads this service, so authority checks use it.
    """
    return PostgresProductApprovalService(app_conn_factory)


def _change(members, target="staff", *, actor="owner", expected="staff", role="store_manager"):
    return members["client"].post(
        f"/v1/control/members/{members['ids'].get(target, target)}/role",
        headers={"Authorization": f"Bearer {actor}"},
        json={"expectedRole": expected, "role": role, "reason": "Change this grant's duties"},
    )


def _grant(pg_admin, membership_id):
    return pg_admin.execute(
        "SELECT role,status,store_id FROM tenant_memberships WHERE id=%s", (membership_id,)
    ).fetchone()


def _events(pg_admin):
    return pg_admin.execute(
        "SELECT target,diff_ref FROM audit_log WHERE tenant_id=%s "
        "AND action='membership.role_changed' ORDER BY target",
        (DB_TENANT_A,),
    ).fetchall()


@pytest.mark.parametrize("duplicate_status", ["active", "suspended"])
def test_role_change_replaces_duplicate_grant_preserves_other_roles_stores_and_status(
    members, pg_admin, stores, duplicate_status
):
    duplicate = str(uuid4())
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,%s,%s)",
        (duplicate, *members["grants"]["staff"], duplicate_status),
    )
    response = _change(members)
    assert response.status_code == 200, response.text
    assert response.json()["affected_memberships"] == 2
    assert _grant(pg_admin, members["ids"]["staff"])["role"] == "store_manager"
    assert _grant(pg_admin, duplicate)["role"] == "store_manager"
    assert _grant(pg_admin, duplicate)["status"] == duplicate_status
    assert _grant(pg_admin, members["ids"]["staff_second"])["role"] == "staff"
    assert _grant(pg_admin, members["ids"]["staff_other_role"])["role"] == "auditor"
    # Old signed role claims keep only their independent store grant.
    old_stores = stores.list_stores(members["identities"]["staff"])
    assert [row["id"] for row in old_stores] == [members["second_store"]]
    new_identity = ProductIdentity(
        DB_TENANT_A, members["actors"]["staff"], "store_manager", DB_STORE_A
    )
    assert [row["id"] for row in stores.list_stores(new_identity)] == [DB_STORE_A]
    events = _events(pg_admin)
    assert {row["target"] for row in events} == {members["ids"]["staff"], duplicate}
    for row in events:
        event = json.loads(row["diff_ref"])
        assert event["previous_role"] == "staff" and event["role"] == "store_manager"
        assert event["affected_membership_ids"] == sorted([members["ids"]["staff"], duplicate])
    assert _change(members).json()["changed"] is False
    assert len(_events(pg_admin)) == 2


@pytest.mark.parametrize(
    "actor,target,expected,role,status",
    [
        ("manager", "staff", "staff", "store_manager", 403),
        ("manager", "staff_second", "staff", "staff", 403),
        ("manager", "manager", "store_manager", "staff", 403),
        ("hq", "owner", "owner", "hq_admin", 403),
        ("hq", "hq", "hq_admin", "owner", 403),
        ("staff", "manager", "store_manager", "staff", 403),
        ("staff_other_role", "manager", "store_manager", "staff", 403),
        ("owner", "other", "staff", "store_manager", 404),
        ("owner", "staff", "auditor", "store_manager", 409),
        ("owner", "staff", "staff", "hq_admin", 409),
        ("owner", "owner", "owner", "store_manager", 409),
    ],
)
def test_role_change_matrix_and_tenant_isolation_fail_without_effect(
    members, pg_admin, actor, target, expected, role, status
):
    before = _grant(pg_admin, members["ids"][target])
    response = _change(members, target, actor=actor, expected=expected, role=role)
    assert response.status_code == status, response.text
    assert _grant(pg_admin, members["ids"][target]) == before
    assert _events(pg_admin) == []


def test_manager_can_only_confirm_existing_staff_role(members, pg_admin):
    response = _change(members, actor="manager", role="staff")
    assert response.status_code == 200 and response.json()["changed"] is False
    assert _events(pg_admin) == []


def test_existing_destination_grant_is_not_merged(members, pg_admin):
    response = _change(members, role="auditor")
    assert response.status_code == 409
    assert response.json()["detail"] == "membership_role_already_granted"
    assert _grant(pg_admin, members["ids"]["staff"])["role"] == "staff"
    assert _events(pg_admin) == []


@pytest.mark.parametrize("inactive_status", ["inactive", "suspended"])
def test_inactive_target_cannot_be_reactivated_by_role_change(members, pg_admin, inactive_status):
    pg_admin.execute(
        "UPDATE tenant_memberships SET status=%s WHERE id=%s",
        (inactive_status, members["ids"]["staff"]),
    )
    response = _change(members)
    assert response.status_code == 409 and response.json()["detail"] == "membership_not_active"
    assert _grant(pg_admin, members["ids"]["staff"])["status"] == inactive_status
    assert _events(pg_admin) == []


def test_frozen_manager_claims_do_not_authorize_after_demotion(members, pg_admin):
    assert _change(members, "manager", expected="store_manager", role="staff").status_code == 200
    response = _change(members, actor="manager", role="staff")
    assert response.status_code == 403
    assert _grant(pg_admin, members["ids"]["staff"])["role"] == "staff"


def test_last_owner_counts_people_even_with_tenantwide_legacy_duplicates(members, pg_admin):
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
    response = _change(members, "owner", expected="owner", role="hq_admin")
    assert response.status_code == 409 and response.json()["detail"] == "last_tenant_owner"
    assert _events(pg_admin) == []


def test_tenantwide_legacy_store_rows_change_together_without_carrying_store_authority(
    members, pg_admin
):
    duplicate = str(uuid4())
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (duplicate, DB_TENANT_A, members["actors"]["owner2"], DB_STORE_A),
    )
    response = _change(members, "owner2", expected="owner", role="hq_admin")
    assert response.status_code == 200, response.text
    assert response.json()["affected_memberships"] == 2
    assert _grant(pg_admin, duplicate)["role"] == "hq_admin"
    # Explicit tenant-to-store conversion is required even when the legacy row has a store.
    refused = _change(members, duplicate, expected="hq_admin", role="staff")
    assert refused.status_code == 409
    assert refused.json()["detail"] == "membership_scope_change_requires_explicit_grant"


def test_last_admin_cannot_be_removed_by_implicit_scope_conversion(members, pg_admin):
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='inactive' WHERE tenant_id=%s AND role='owner'",
        (DB_TENANT_A,),
    )
    response = _change(members, "hq", actor="hq", expected="hq_admin", role="staff")
    assert response.status_code == 409
    assert response.json()["detail"] == "membership_scope_change_requires_explicit_grant"
    assert _grant(pg_admin, members["ids"]["hq"])["role"] == "hq_admin"
    assert _events(pg_admin) == []


def test_audit_failure_rolls_back_role_and_old_authority(members, pg_admin, stores, monkeypatch):
    def fail():
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(control_plane, "uuid4", fail)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        _change(members, "manager", expected="store_manager", role="staff")
    assert _grant(pg_admin, members["ids"]["manager"])["role"] == "store_manager"
    assert stores.list_stores(members["identities"]["manager"])


def _invite_manager(issuer, members):
    return issuer.issue(
        members["identities"]["owner"],
        store_id=DB_STORE_A,
        role="store_manager",
        invitee_label="Manager",
        ttl_days=7,
    ).token


def _accept_manager(acceptance, members, token):
    actor_id = members["actors"]["manager"]
    return acceptance.accept(
        UserScopeIdentity(actor_id=actor_id, subject=actor_id),
        token,
        name="Manager",
        self_consent_ref="consent:test",
        birth_date=date(1990, 1, 1),
        hire_date=date(2020, 1, 1),
    )


def test_retained_invitation_cannot_restore_role_after_in_place_demotion_or_new_invite(
    members, pg_admin, app_conn_factory, admin_conn_factory
):
    issuer = PostgresStaffInvitationService(app_conn_factory)
    directory = MagicMock()
    acceptance = PostgresInvitationAcceptanceService(admin_conn_factory, auth_directory=directory)
    old_token = _invite_manager(issuer, members)
    assert _change(members, "manager", expected="store_manager", role="staff").status_code == 200
    with pytest.raises(InvitationReactivationConflict):
        _accept_manager(acceptance, members, old_token)
    directory.assign_tenant.assert_not_called()
    assert _grant(pg_admin, members["ids"]["manager"])["role"] == "staff"
    # A newly issued invitation remains an explicit independent grant, as before.
    _accept_manager(acceptance, members, _invite_manager(issuer, members))
    with pytest.raises(InvitationReactivationConflict):
        _accept_manager(acceptance, members, old_token)
    assert directory.assign_tenant.call_count == 1


def test_accept_racing_demotion_never_leaves_old_manager_authority(
    members, pg_admin, stores, app_conn_factory, admin_conn_factory
):
    token = _invite_manager(PostgresStaffInvitationService(app_conn_factory), members)
    acceptance = PostgresInvitationAcceptanceService(admin_conn_factory, auth_directory=MagicMock())
    barrier = Barrier(2)

    def accepting():
        barrier.wait(timeout=10)
        try:
            _accept_manager(acceptance, members, token)
            return "accepted_before_change"
        except InvitationReactivationConflict:
            return "refused_after_change"

    def changing():
        barrier.wait(timeout=10)
        return _change(members, "manager", expected="store_manager", role="staff")

    with ThreadPoolExecutor(max_workers=2) as pool:
        accepted = pool.submit(accepting)
        changed = pool.submit(changing)
        assert accepted.result(timeout=15) in {"accepted_before_change", "refused_after_change"}
        assert changed.result(timeout=15).status_code == 200
    assert _grant(pg_admin, members["ids"]["manager"])["role"] == "staff"
    with pytest.raises(PermissionDenied):
        stores.list_stores(members["identities"]["manager"])


def test_competing_role_requests_apply_one_change_and_report_conflict(members, pg_admin):
    barrier = Barrier(2)

    def changing(role):
        barrier.wait(timeout=10)
        return _change(members, "manager", expected="store_manager", role=role)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(changing, role) for role in ("staff", "auditor")]
        results = [future.result(timeout=15) for future in futures]
    assert sorted(response.status_code for response in results) == [200, 409]
    assert len(_events(pg_admin)) == 1


def test_owner_demotion_racing_other_owner_end_preserves_one_owner(members, pg_admin):
    barrier = Barrier(2)

    def changing():
        barrier.wait(timeout=10)
        return _change(members, "owner", expected="owner", role="hq_admin")

    def ending():
        barrier.wait(timeout=10)
        try:
            members["service"].end_membership(
                members["identities"]["owner2"], members["ids"]["owner2"], reason="Self departure"
            )
            return 200
        except MemberLifecycleConflict:
            return 409

    with ThreadPoolExecutor(max_workers=2) as pool:
        changed = pool.submit(changing)
        ended = pool.submit(ending)
        results = [changed.result(timeout=15).status_code, ended.result(timeout=15)]
    assert sorted(results) == [200, 409]
    remaining = pg_admin.execute(
        "SELECT count(DISTINCT user_id) AS n FROM tenant_memberships "
        "WHERE tenant_id=%s AND role='owner' AND status='active'",
        (DB_TENANT_A,),
    ).fetchone()["n"]
    assert remaining == 1


def test_end_racing_role_change_cannot_leave_the_target_active(members, pg_admin):
    barrier = Barrier(2)

    def changing():
        barrier.wait(timeout=10)
        return _change(members)

    def ending():
        barrier.wait(timeout=10)
        return members["service"].end_membership(
            members["identities"]["owner"], members["ids"]["staff"], reason="End this grant"
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        changed = pool.submit(changing)
        ended = pool.submit(ending)
        assert changed.result(timeout=15).status_code in {200, 409}
        assert ended.result(timeout=15)["changed"] is True
    assert _grant(pg_admin, members["ids"]["staff"])["status"] == "inactive"
