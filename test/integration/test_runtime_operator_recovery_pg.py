"""Operator recovery requires current membership, an explicit target and CAS."""

from __future__ import annotations

from datetime import timedelta

import pytest

from test.conftest import DB_TENANT_A
from test.integration.test_manager_case_api_pg import (
    _NOW,
    _OWNER,
    _auth,
    client_and_case,
)
from test.integration.test_manager_case_approval_outbox_pg import (
    _OWNER as _LINKED_OWNER,
)
from test.integration.test_manager_case_approval_outbox_pg import (
    _mutation,
    _seed_active_run_case,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]
__all__ = ["client_and_case"]


def _durable_rows(admin):
    return {
        table: admin.execute(f"SELECT to_jsonb(t) AS row FROM {table} t").fetchall()
        for table in (
            "manager_cases",
            "manager_case_events",
            "graph_runs",
            "approval_requests",
            "outbox",
            "graph_resumes",
        )
    }


def _body(version=1):
    return {
        "actor_intent": "take responsibility for the explicitly selected case",
        "client_observed_at": _NOW.isoformat(),
        "expected_case_version": version,
        "idempotency_key": "runtime-operator-recovery",
    }


@pytest.mark.parametrize("command", ["stop", "takeover", "resume-monitoring"])
@pytest.mark.parametrize("revocation", ["revoked", "demoted"])
def test_cached_owner_identity_cannot_recover_after_current_authority_changes(
    client_and_case,
    pg_admin,
    command,
    revocation,
):
    client, case = client_and_case
    assert (
        client.get(f"/v1/manager/cases/{case.case_id}", headers=_auth("owner")).status_code == 200
    )
    if revocation == "revoked":
        pg_admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
            (DB_TENANT_A, _OWNER),
        )
    else:
        pg_admin.execute(
            "UPDATE tenant_memberships SET role='staff' WHERE tenant_id=%s AND user_id=%s",
            (DB_TENANT_A, _OWNER),
        )
    before = _durable_rows(pg_admin)
    body = _body()
    if command == "resume-monitoring":
        body.update(
            monitoring_ref="monitoring:runtime-operator",
            next_check_at=(_NOW + timedelta(minutes=30)).isoformat(),
            evidence_refs=["evidence:runtime-operator"],
        )
    response = client.post(
        f"/v1/manager/cases/{case.case_id}/{command}",
        headers=_auth("owner"),
        json=body,
    )
    assert response.status_code == 403, response.text
    assert _durable_rows(pg_admin) == before


def test_takeover_is_audited_once_and_replay_still_checks_current_authority(
    pg_admin,
    app_conn_factory,
    seed_tenants,
):
    client, case, run_id = _seed_active_run_case(
        pg_admin, app_conn_factory, seed_tenants, status="running", leased=True
    )
    path = f"/v1/manager/cases/{case.case_id}/takeover"
    body = _mutation("runtime-operator-takeover")
    before = _durable_rows(pg_admin)
    first = client.post(path, headers=_auth("owner"), json=body)
    assert first.status_code == 200, first.text
    assert first.json()["lifecycle"] == "needs_takeover"
    assert first.json()["version"] == 2
    settled = _durable_rows(pg_admin)
    assert len(settled["manager_case_events"]) == len(before["manager_case_events"]) + 1
    assert len(settled["graph_runs"]) == len(before["graph_runs"])
    stop = pg_admin.execute(
        "SELECT stop_requested_by,stop_requested_at FROM graph_runs WHERE run_id=%s", (run_id,)
    ).fetchone()
    assert stop["stop_requested_by"] == _LINKED_OWNER and stop["stop_requested_at"] is not None
    for table in ("approval_requests", "outbox", "graph_resumes"):
        assert settled[table] == before[table]
    replay = client.post(path, headers=_auth("owner"), json=body)
    assert replay.status_code == 200
    assert _durable_rows(pg_admin) == settled
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, _LINKED_OWNER),
    )
    denied_replay = client.post(path, headers=_auth("owner"), json=body)
    assert denied_replay.status_code == 403
    assert _durable_rows(pg_admin) == settled


def test_recovery_rejects_missing_or_stale_cas_and_a_foreign_target(client_and_case, pg_admin):
    client, case = client_and_case
    path = f"/v1/manager/cases/{case.case_id}/takeover"
    before = _durable_rows(pg_admin)
    stale = client.post(path, headers=_auth("owner"), json=_body(version=2))
    assert stale.status_code == 409
    missing = _body()
    del missing["expected_case_version"]
    assert client.post(path, headers=_auth("owner"), json=missing).status_code == 422
    assert client.post(path, headers=_auth("other"), json=_body()).status_code == 404
    assert _durable_rows(pg_admin) == before
