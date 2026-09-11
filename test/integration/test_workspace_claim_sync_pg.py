"""PLAN_66 IAM-02: refresh provider membership claims from current DB authority.

The user-scope login token supplies the provider subject.  No actor-id reverse
mapping or external provider is used by these tests; the directory is a recording
boundary so the database selection and rollback contract remain observable.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.domain.errors import IllegalTransition
from src.infrastructure.api.onboarding import PostgresWorkspaceProvisioningService

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration import test_member_lifecycle_pg as lifecycle

pytestmark = pytest.mark.integration
members = lifecycle.members


class _Directory:
    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[dict[str, str | None]] = []
        self.fail = fail

    def assign_tenant(
        self, *, subject: str, tenant_id: str, role: str, store_id: str | None = None
    ) -> None:
        self.calls.append(
            {"subject": subject, "tenant_id": tenant_id, "role": role, "store_id": store_id}
        )
        if self.fail:
            raise RuntimeError("directory unavailable")


def _insert_user(pg_admin: Any, *, actor: str, role: str, store_id: str | None) -> None:
    pg_admin.execute(
        "INSERT INTO users(id,tenant_id,store_id,role) VALUES (%s,%s,%s,%s)",
        (actor, DB_TENANT_A, store_id, role),
    )


def _extra_store(pg_admin: Any) -> str:
    store_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'claim-sync extra')",
        (store_id, DB_TENANT_A),
    )
    return store_id


def _insert_membership(
    pg_admin: Any, *, actor: str, role: str, store_id: str | None, status: str = "active"
) -> str:
    membership_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,%s,%s)",
        (membership_id, DB_TENANT_A, actor, store_id, role, status),
    )
    return membership_id


def test_existing_user_syncs_the_current_single_membership_to_provider(
    seed_tenants: Any, admin_conn_factory: Any, pg_admin: Any
) -> None:
    actor = str(uuid4())
    subject = "identity-platform-subject-1"
    _insert_user(pg_admin, actor=actor, role="staff", store_id=DB_STORE_A)
    _insert_membership(pg_admin, actor=actor, role="staff", store_id=DB_STORE_A)
    directory = _Directory()

    workspace = PostgresWorkspaceProvisioningService(
        admin_conn_factory, auth_directory=directory
    ).provision(UserScopeIdentity(actor_id=actor, subject=subject))

    assert workspace.requires_token_refresh is True
    assert directory.calls == [
        {
            "subject": subject,
            "tenant_id": DB_TENANT_A,
            "role": "staff",
            "store_id": DB_STORE_A,
        }
    ]


def test_multiple_active_memberships_use_the_exact_current_projection(
    seed_tenants: Any, admin_conn_factory: Any, pg_admin: Any
) -> None:
    """A multi-store user must keep the grant already represented in ``users``.

    This prevents claim refresh from choosing an arbitrary active store based on
    database row order when the projection is still a valid authority pointer.
    """
    actor = str(uuid4())
    extra_store = _extra_store(pg_admin)
    _insert_user(pg_admin, actor=actor, role="store_manager", store_id=DB_STORE_A)
    _insert_membership(pg_admin, actor=actor, role="store_manager", store_id=DB_STORE_A)
    _insert_membership(pg_admin, actor=actor, role="staff", store_id=extra_store)
    directory = _Directory()

    PostgresWorkspaceProvisioningService(admin_conn_factory, auth_directory=directory).provision(
        UserScopeIdentity(actor_id=actor, subject="subject-valid-projection")
    )

    assert directory.calls == [
        {
            "subject": "subject-valid-projection",
            "tenant_id": DB_TENANT_A,
            "role": "store_manager",
            "store_id": DB_STORE_A,
        }
    ]


def test_one_stale_projection_is_repaired_before_claim_sync(
    seed_tenants: Any, admin_conn_factory: Any, pg_admin: Any
) -> None:
    actor = str(uuid4())
    extra_store = _extra_store(pg_admin)
    _insert_user(pg_admin, actor=actor, role="staff", store_id=extra_store)
    _insert_membership(pg_admin, actor=actor, role="store_manager", store_id=DB_STORE_A)
    directory = _Directory()

    PostgresWorkspaceProvisioningService(admin_conn_factory, auth_directory=directory).provision(
        UserScopeIdentity(actor_id=actor, subject="subject-repair")
    )

    row = pg_admin.execute(
        "SELECT role,store_id::text AS store_id FROM users WHERE id=%s", (actor,)
    ).fetchone()
    assert (row["role"], row["store_id"]) == ("store_manager", DB_STORE_A)
    assert directory.calls[0]["role"] == "store_manager"
    assert directory.calls[0]["store_id"] == DB_STORE_A


def test_multiple_active_memberships_without_a_valid_projection_fail_closed(
    seed_tenants: Any, admin_conn_factory: Any, pg_admin: Any
) -> None:
    actor = str(uuid4())
    extra_store = _extra_store(pg_admin)
    _insert_user(pg_admin, actor=actor, role="auditor", store_id=DB_STORE_A)
    _insert_membership(pg_admin, actor=actor, role="staff", store_id=DB_STORE_A)
    _insert_membership(pg_admin, actor=actor, role="staff", store_id=extra_store)
    directory = _Directory()

    with pytest.raises(IllegalTransition, match="membership_claim_ambiguous"):
        PostgresWorkspaceProvisioningService(
            admin_conn_factory, auth_directory=directory
        ).provision(UserScopeIdentity(actor_id=actor, subject="subject-ambiguous"))

    assert directory.calls == []
    row = pg_admin.execute(
        "SELECT role,store_id::text AS store_id FROM users WHERE id=%s", (actor,)
    ).fetchone()
    assert (row["role"], row["store_id"]) == ("auditor", DB_STORE_A)


def test_directory_failure_rolls_back_projection_repair(
    seed_tenants: Any, admin_conn_factory: Any, pg_admin: Any
) -> None:
    actor = str(uuid4())
    extra_store = _extra_store(pg_admin)
    _insert_user(pg_admin, actor=actor, role="staff", store_id=extra_store)
    _insert_membership(pg_admin, actor=actor, role="store_manager", store_id=DB_STORE_A)
    directory = _Directory(fail=True)

    with pytest.raises(RuntimeError, match="directory unavailable"):
        PostgresWorkspaceProvisioningService(
            admin_conn_factory, auth_directory=directory
        ).provision(UserScopeIdentity(actor_id=actor, subject="subject-fail"))

    row = pg_admin.execute(
        "SELECT role,store_id::text AS store_id FROM users WHERE id=%s", (actor,)
    ).fetchone()
    assert (row["role"], row["store_id"]) == ("staff", extra_store)


def test_inactive_only_membership_never_writes_provider_claim(
    seed_tenants: Any, admin_conn_factory: Any, pg_admin: Any
) -> None:
    actor = str(uuid4())
    _insert_user(pg_admin, actor=actor, role="staff", store_id=DB_STORE_A)
    _insert_membership(pg_admin, actor=actor, role="staff", store_id=DB_STORE_A, status="inactive")
    directory = _Directory()

    with pytest.raises(IllegalTransition, match="membership_claim_unavailable"):
        PostgresWorkspaceProvisioningService(
            admin_conn_factory, auth_directory=directory
        ).provision(UserScopeIdentity(actor_id=actor, subject="subject-inactive"))
    assert directory.calls == []


def test_role_change_updates_projection_used_by_the_next_user_scope_refresh(
    members: Any, pg_admin: Any, admin_conn_factory: Any
) -> None:
    actor = members["actors"]["staff"]
    pg_admin.execute(
        "INSERT INTO users(id,tenant_id,store_id,role) VALUES (%s,%s,%s,'staff')",
        (actor, DB_TENANT_A, DB_STORE_A),
    )
    response = members["client"].post(
        f"/v1/control/members/{members['ids']['staff']}/role",
        headers={"Authorization": "Bearer owner"},
        json={"expectedRole": "staff", "role": "store_manager", "reason": "운영 책임 변경"},
    )
    assert response.status_code == 200, response.text
    projection = pg_admin.execute(
        "SELECT role,store_id::text AS store_id FROM users WHERE id=%s", (actor,)
    ).fetchone()
    assert (projection["role"], projection["store_id"]) == ("store_manager", DB_STORE_A)

    directory = _Directory()
    PostgresWorkspaceProvisioningService(admin_conn_factory, auth_directory=directory).provision(
        UserScopeIdentity(actor_id=actor, subject="subject-after-role-change")
    )
    assert directory.calls[0]["role"] == "store_manager"
    assert directory.calls[0]["store_id"] == DB_STORE_A
