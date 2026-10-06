"""Real F03 producer/approval/handler/read seams on synthetic app-role Postgres.

The existing explicit resume-consumption fixture is used after human approval;
these tests do not claim to verify the outer graph resume or a live identity.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.run_context import RunContextResolver
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.core import Actor
from src.infrastructure.api.main import create_app
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.composition import build_prepared_decision_driver
from src.infrastructure.kernel.approval_reader import PostgresApprovalProcessor
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregatePermanentDispatchError,
    PostgresAggregateDispatchAuthorizer,
    _BoundAuthorizationGuard,
)
from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.schedule_approval import build_schedule_aggregate_registry

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_aggregate_approval_saga_pg import _make_dispatchable
from test.integration.test_product_workflow_gateway_pg import _OWNER, _gateway, _seed_runtime
from test.integration.test_schedule_api_pg import (
    _NOW,
    _auth,
    _create_cycle,
    _draft_payload,
)
from test.integration.test_schedule_api_pg import (
    schedule_client as schedule_client,
)
from test.integration.test_schedule_vacancy_response_authority_pg import _BeforeCommitConnection

pytestmark = pytest.mark.integration


def _approved_commit(schedule_client, app_conn_factory, *, prepare_inputs=None):
    client, admin = schedule_client
    cycle = _create_cycle(client)
    available = client.put(
        f"/v1/schedules/cycles/{cycle}/availability/me",
        headers=_auth("staff-a"),
        json={
            "expected_version": 0,
            "available_windows": [
                {"start_at": "2026-07-13T00:00:00Z", "end_at": "2026-07-13T08:00:00Z"}
            ],
            "idempotency_key": "confirmation-visibility:availability",
        },
    )
    assert available.status_code == 200, available.text
    if prepare_inputs is not None:
        prepare_inputs()
    original_shift_count = admin.execute("SELECT count(*) AS n FROM shifts").fetchone()["n"]
    drafted = client.post(
        f"/v1/schedules/cycles/{cycle}/drafts",
        headers=_auth("manager"),
        json=_draft_payload(0, key="confirmation-visibility:draft"),
    )
    assert drafted.status_code == 201, drafted.text
    draft = drafted.json()
    assert draft["approval_ready"] is True
    _seed_runtime(
        admin, tenant_id=DB_TENANT_A, store_id=DB_STORE_A, allowed_tools='["schedule_confirm"]'
    )
    approver_id = str(uuid4())
    admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, approver_id, DB_STORE_A),
    )
    requester = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    runtime_client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: requester,
            schedule_service=PostgresScheduleService(
                app_conn_factory, clock=lambda: _NOW, runtime_gateway=_gateway(app_conn_factory)
            ),
        )
    )
    prepared = runtime_client.post(
        f"/v1/schedules/drafts/{draft['id']}/approval-request",
        headers=_auth("requester"),
        json={
            "channel": "app",
            "expected_cost_per_recipient_krw": 0,
            "execute_before": (datetime.now(UTC) + timedelta(hours=2)).isoformat(),
            "idempotency_key": "confirmation-visibility:prepare",
        },
    )
    assert prepared.status_code == 201, prepared.text
    preparation = prepared.json()
    assert preparation["runtime_linkage_status"] == "queued"
    scope = GucTenantScope(DB_TENANT_A)
    claimed = PostgresRunQueue(app_conn_factory).claim_due(
        "f03-visibility-producer", scope, limit=1
    )
    assert len(claimed) == 1 and claimed[0].run_id == preparation["run_id"]
    ctx = RunContextResolver(run_store=PostgresRunStateStore(app_conn_factory)).resolve(
        claimed[0].run_id,
        scope,
        lease_owner=claimed[0].lease_owner or None,
        run_version=claimed[0].run_version,
    )
    outcome = build_prepared_decision_driver(app_conn_factory)(ctx, scope)
    assert outcome is not None and outcome.termination_reason == "waiting_approval"
    assert PostgresRunQueue(app_conn_factory).settle(
        claimed[0].run_id,
        scope,
        worker_id=claimed[0].lease_owner,
        run_version=claimed[0].run_version,
        done=outcome.done,
        termination_reason=outcome.termination_reason,
        event_name=outcome.event_name,
    )
    approval = admin.execute(
        "SELECT id::text,preview_hash,status FROM approval_requests WHERE run_id=%s",
        (claimed[0].run_id,),
    ).fetchone()
    assert approval["status"] == "pending"
    assert admin.execute("SELECT count(*) AS n FROM shifts").fetchone()["n"] == original_shift_count
    PostgresApprovalProcessor(app_conn_factory).approve(
        approval["id"],
        scope,
        approver=Actor(id=approver_id, role="tenant", tenant_id=DB_TENANT_A),
        expected_preview_hash=approval["preview_hash"],
    )
    _make_dispatchable(admin, app_conn_factory, scope, approval["id"], claimed[0].run_id)
    saga = PostgresAggregateSagaService(app_conn_factory)
    commit = saga.claim_next(scope, worker_id="f03-visibility-handler")
    assert commit is not None and commit.step_index == 0
    registry = build_schedule_aggregate_registry(app_conn_factory)
    spec = registry.resolve(commit)
    assert spec is not None
    assert saga.confirm_dispatch(
        commit,
        scope,
        authorization_guard=_BoundAuthorizationGuard(
            PostgresAggregateDispatchAuthorizer(app_conn_factory),
            commit,
            scope,
            spec,
        ),
    )
    return client, admin, scope, saga, commit, spec, preparation, draft


def _snapshot(admin):
    result = {}
    for table in ("shifts", "schedule_confirmations", "schedule_cycles", "notification_deliveries"):
        result[table] = admin.execute(
            f"SELECT row_to_json(row) AS row FROM {table} row ORDER BY id"
        ).fetchall()
    return result


def test_approved_handler_shifts_are_visible_on_both_real_schedule_read_surfaces(
    schedule_client, app_conn_factory
):
    client, admin, scope, _saga, claim, spec, preparation, draft = _approved_commit(
        schedule_client, app_conn_factory
    )
    receipt = spec.handler(claim, scope)
    assert receipt.startswith("state:schedule_confirmations:")
    shifts = admin.execute(
        "SELECT id::text,shift_id,status FROM shifts WHERE tenant_id=%s", (DB_TENANT_A,)
    ).fetchall()
    assert len(shifts) == 1
    params = {"store_id": DB_STORE_A, "date_from": "2026-07-13", "date_to": "2026-07-19"}
    owner = client.get("/v1/schedules", headers=_auth("manager"), params=params)
    staff = client.get("/v1/schedules/me", headers=_auth("staff-a"), params=params)
    assert owner.status_code == staff.status_code == 200
    assert [s["id"] for s in owner.json()["data"]["confirmed_shifts"]] == [shifts[0]["id"]]
    assert [s["shift_id"] for s in staff.json()["data"]["shifts"]] == ["assignment-a"]
    assert shifts[0]["status"] == "committed"
    assert staff.json()["data"]["cycle_state"] == "published"
    assert admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 0


@pytest.mark.parametrize("changed_inputs", [False, True])
def test_lost_child_receipt_retry_returns_same_committed_receipt_without_new_effect(
    schedule_client, app_conn_factory, changed_inputs
):
    client, admin, scope, _saga, claim, spec, preparation, _draft = _approved_commit(
        schedule_client, app_conn_factory
    )
    receipt = spec.handler(claim, scope)
    # The actual commit happened, but finish_step did not: reproduce that exact
    # delivery seam rather than inventing a second approval or a new child key.
    if changed_inputs:
        changed = client.put(
            f"/v1/schedules/cycles/{preparation['cycle_id']}/availability/me",
            headers=_auth("staff-a"),
            json={
                "expected_version": 1,
                "available_windows": [],
                "idempotency_key": "confirmation-visibility:later-input",
            },
        )
        assert changed.status_code == 200, changed.text
    before = _snapshot(admin)
    assert spec.handler(claim, scope) == receipt
    assert _snapshot(admin) == before


def test_new_effect_with_stale_inputs_still_fails_without_shifts_or_confirmation(
    schedule_client, app_conn_factory
):
    client, admin, scope, _saga, claim, spec, preparation, _draft = _approved_commit(
        schedule_client, app_conn_factory
    )
    changed = client.put(
        f"/v1/schedules/cycles/{preparation['cycle_id']}/availability/me",
        headers=_auth("staff-a"),
        json={
            "expected_version": 1,
            "available_windows": [],
            "idempotency_key": "confirmation-visibility:stale",
        },
    )
    assert changed.status_code == 200, changed.text
    before = _snapshot(admin)
    with pytest.raises(AggregatePermanentDispatchError, match="inputs changed"):
        spec.handler(claim, scope)
    assert _snapshot(admin) == before


def test_parallel_exact_handler_calls_commit_one_shift_and_restore_one_receipt(
    schedule_client, app_conn_factory, monkeypatch
):
    _client, admin, scope, _saga, claim, spec, _preparation, _draft = _approved_commit(
        schedule_client, app_conn_factory
    )
    handler_class = type(spec.handler.__self__)
    original = handler_class._load_payload
    barrier = Barrier(2)

    def load_together(cur, current_claim):
        result = original(cur, current_claim)
        barrier.wait(timeout=5)
        return result

    monkeypatch.setattr(handler_class, "_load_payload", staticmethod(load_together))
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(spec.handler, claim, scope)
        second = pool.submit(spec.handler, claim, scope)
        results = [first.result(timeout=10), second.result(timeout=10)]
    assert results[0] == results[1]
    assert admin.execute("SELECT count(*) AS n FROM shifts").fetchone()["n"] == 1
    assert admin.execute("SELECT count(*) AS n FROM schedule_confirmations").fetchone()["n"] == 1


def test_failure_after_actual_shift_and_cycle_writes_rolls_back_confirmation_bundle(
    schedule_client, app_conn_factory
):
    _client, admin, scope, _saga, claim, _spec, _preparation, _draft = _approved_commit(
        schedule_client, app_conn_factory
    )
    before = _snapshot(admin)
    observed = []

    def fail_before_commit(conn):
        # Delegate every real SQL statement, then fail after all actual writes.
        assert conn.execute("SELECT count(*) FROM shifts").fetchone()[0] == 1
        assert conn.execute("SELECT status FROM schedule_cycles").fetchone()[0] == "confirmed"
        assert conn.execute("SELECT count(*) FROM schedule_confirmations").fetchone()[0] == 1
        observed.append(conn.info.backend_pid)
        raise AggregatePermanentDispatchError("synthetic failure after actual schedule writes")

    spec = build_schedule_aggregate_registry(
        lambda: _BeforeCommitConnection(app_conn_factory(), fail_before_commit)
    ).resolve(claim)
    assert spec is not None
    with pytest.raises(AggregatePermanentDispatchError, match="after actual schedule writes"):
        spec.handler(claim, scope)
    assert len(observed) == 1
    assert _snapshot(admin) == before
