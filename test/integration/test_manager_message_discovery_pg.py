"""PLAN68 K04: the worker finds due receipts as metadata only, never private content."""

from datetime import UTC, datetime

import pytest
from psycopg.errors import InsufficientPrivilege
from src.domain.entities.manager_conversation import DueManagerMessage
from src.domain.errors import InvalidValue

from test.integration.test_manager_message_processing_pg import claim
from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration


def due(env, **changes):
    values = dict(tenant_id=env["access"].tenant_id, limit=10)
    values.update(changes)
    return env["processing"].due_messages(**values)


def test_pending_receipt_is_discovered_with_owner_identity_only(env):
    found = due(env)
    assert found == (
        DueManagerMessage(
            tenant_id=env["access"].tenant_id,
            message_id=env["message"].message_id,
            owner_actor_id=env["access"].actor_id,
            owner_role="owner",
        ),
    )


def test_claimed_receipt_stays_visible_so_the_same_worker_can_resume(env):
    assert claim(env) is not None
    assert [item.message_id for item in due(env)] == [env["message"].message_id]


def test_terminal_receipt_other_tenant_and_revoked_owner_are_not_discovered(env):
    assert due(env, tenant_id=env["seeds"]["tenant_b"]) == ()
    membership = "UPDATE tenant_memberships SET status=%s WHERE user_id=%s"
    env["admin"].execute(membership, ("inactive", env["access"].actor_id))
    assert due(env) == ()
    # Retirement turns the receipt terminal; restoring access must not revive it.
    retired = env["processing"].retire_unprocessable(
        tenant_id=env["access"].tenant_id,
        message_id=env["message"].message_id,
        now=datetime.now(UTC),
    )
    assert retired is not None and retired.error_code == "access_revoked"
    env["admin"].execute(membership, ("active", env["access"].actor_id))
    assert due(env) == ()


def test_app_role_cannot_enumerate_other_owners_receipts(env):
    with env["app"]() as conn, pytest.raises(InsufficientPrivilege):
        conn.execute("SELECT * FROM app.due_manager_messages(%s,%s)", (env["access"].tenant_id, 10))


@pytest.mark.parametrize("limit", [0, 101, True])
def test_unbounded_discovery_is_rejected_before_the_database(env, limit):
    with pytest.raises(InvalidValue):
        due(env, limit=limit)
