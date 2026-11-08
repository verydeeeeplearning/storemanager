"""Browser return fixtures are removable without deleting other governance records."""

from uuid import uuid4

import pytest
from psycopg.rows import tuple_row
from scripts.e2e import reset_live_e2e as resetter

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_governance_lifecycle_pg import _identity
from test.integration.test_governance_return_artifact_pg import (
    _return_for_replacement,
)
from test.integration.test_governance_return_artifact_pg import (
    governance as governance,
)

pytestmark = pytest.mark.integration
AUTHORITY = "synthetic://return-before-policy-source"


def fixture_chain(governance, pg_admin, monkeypatch):
    monkeypatch.setattr(resetter, "DEV_TENANT_ID", DB_TENANT_A)
    monkeypatch.setattr(resetter, "DEV_STORE_ID", DB_STORE_A)
    monkeypatch.setattr(resetter, "DEV_ACTOR_ID", _identity().actor_id)
    item, _, _, _ = _return_for_replacement(governance)
    pg_admin.execute(
        "UPDATE store_offboarding_requests SET authority_ref=%s WHERE request_id=%s",
        (AUTHORITY, item["requestId"]),
    )
    replacement = governance.replace_store_return_scope(_identity(), item["requestId"])
    return [item["requestId"], replacement["requestId"]]


def trigger_states(pg_admin):
    return pg_admin.execute(
        "SELECT tgname,tgenabled FROM pg_trigger WHERE tgname IN "
        "('store_offboarding_events_append_only','store_offboarding_manifest_items_append_only') "
        "ORDER BY tgname"
    ).fetchall()


@pytest.mark.parametrize("extra_store", [False, True])
def test_return_fixture_reset_preserves_unowned_requests_and_seed_memberships(
    governance, pg_admin, monkeypatch, extra_store
):
    targets = fixture_chain(governance, pg_admin, monkeypatch)
    if extra_store:
        monkeypatch.setattr(resetter, "DEV_STORE_ID", str(uuid4()))
        pg_admin.execute("UPDATE stores SET name='E2E-LIVE-return' WHERE id=%s", (DB_STORE_A,))
    other_store = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'Unowned store')",
        (other_store, DB_TENANT_A),
    )
    retained = []
    for tenant, store, actor, authority in (
        (DB_TENANT_A, DB_STORE_A, _identity().actor_id, "contract://customer-request"),
        (DB_TENANT_A, DB_STORE_A, "other-owner", AUTHORITY),
        (DB_TENANT_A, other_store, _identity().actor_id, AUTHORITY),
        (DB_TENANT_B, DB_STORE_B, _identity().actor_id, AUTHORITY),
    ):
        request_id = str(uuid4())
        retained.append(request_id)
        pg_admin.execute(
            "INSERT INTO store_offboarding_requests(request_id,tenant_id,store_id,requested_by,"
            "authority_ref,effective_at,return_cutoff_at,return_scope,excluded_scope,"
            "manifest_digest,status) VALUES(%s,%s,%s,%s,%s,now(),now(),'[]','[]',%s,'cancelled')",
            (request_id, tenant, store, actor, authority, "a" * 64),
        )
    memberships = pg_admin.execute("SELECT * FROM tenant_memberships ORDER BY id").fetchall()
    triggers = trigger_states(pg_admin)
    with pg_admin.cursor(row_factory=tuple_row) as cur:
        resetter._reset_return_evidence(cur, "E2E-LIVE-")
        resetter._reset_return_evidence(cur, "E2E-LIVE-")
    remaining = pg_admin.execute(
        "SELECT request_id::text AS id FROM store_offboarding_requests ORDER BY request_id"
    ).fetchall()
    assert sorted(row["id"] for row in remaining) == sorted(retained)
    for table in (
        "store_return_artifacts",
        "store_offboarding_events",
        "store_offboarding_manifest_items",
    ):
        assert (
            pg_admin.execute(
                f"SELECT count(*) AS n FROM {table} WHERE request_id=ANY(%s::uuid[])", (targets,)
            ).fetchone()["n"]
            == 0
        )
    assert (
        pg_admin.execute("SELECT * FROM tenant_memberships ORDER BY id").fetchall() == memberships
    )
    assert trigger_states(pg_admin) == triggers


def test_return_fixture_reset_rolls_back_rows_and_trigger_changes_on_failure(
    governance, pg_admin, monkeypatch
):
    fixture_chain(governance, pg_admin, monkeypatch)
    before = pg_admin.execute(
        "SELECT * FROM store_return_artifacts ORDER BY artifact_id"
    ).fetchall()
    assert before
    triggers = trigger_states(pg_admin)

    class FailingCursor:
        connection = pg_admin

        def __init__(self, cursor):
            self.cursor = cursor

        def execute(self, statement, params=None):
            if statement.startswith("DELETE FROM store_offboarding_events"):
                raise RuntimeError("synthetic cleanup failure")
            return self.cursor.execute(statement, params)

        def fetchall(self):
            return self.cursor.fetchall()

    with pg_admin.cursor(row_factory=tuple_row) as cur:
        with pytest.raises(RuntimeError, match="synthetic cleanup failure"):
            resetter._reset_return_evidence(FailingCursor(cur), "E2E-LIVE-")
    assert (
        pg_admin.execute("SELECT * FROM store_return_artifacts ORDER BY artifact_id").fetchall()
        == before
    )
    assert trigger_states(pg_admin) == triggers
