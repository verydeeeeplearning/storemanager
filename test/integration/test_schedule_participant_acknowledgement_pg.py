"""U08 real approval/resume/publication -> explicit self receipt; synthetic PG only."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.composition.parts import build_schedule_service
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import _APP_DSN, DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_schedule_api_pg import _STAFF_A, _STAFF_B, _auth
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_single_owner_approval_pg import (
    _approve,
    _dispatch,
    _settle,
    _staged,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]


def _published(schedule_client, app_conn_factory, monkeypatch):
    state = _staged(schedule_client, app_conn_factory)
    _approve(state)
    (claim,) = state.queue.claim_due("participant-ack-resume", state.scope, limit=1)
    outcome = state.driver(claim, state.scope)
    assert outcome.done and outcome.termination_reason == "completed"
    _settle(state.queue, claim, state.scope, outcome)
    _dispatch(state, app_conn_factory)
    identities = {
        "staff-a": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_A),
        "staff-b": ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_A),
        "wrong-store": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_B),
        "wrong-tenant": ProductIdentity(DB_TENANT_B, _STAFF_A, "staff", DB_STORE_B),
        "wrong-role": ProductIdentity(DB_TENANT_A, _STAFF_A, "owner", DB_STORE_A),
    }
    # The composition selects exactly the approved isolated app connection, never
    # the production aliases which the owning runner removes before pytest.
    monkeypatch.setenv("DATABASE_URL", _APP_DSN)
    service = build_schedule_service()
    assert service is not None
    state.receipts = getattr(service, "participant_receipts", None)
    state.acks = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            schedule_service=service,
        )
    )
    return state


def _read(state, *, token="staff-a", store_id=DB_STORE_A):
    return state.acks.get(
        "/v1/schedules/confirmations/me",
        headers=_auth(token),
        params={
            "store_id": store_id,
            "date_from": "2026-07-13",
            "date_to": "2026-07-19",
        },
    )


def _target(state):
    response = _read(state)
    assert response.status_code == 200, response.text
    (target,) = response.json()["items"]
    return target


def _body(target, *, key="participant:explicit", **changes):
    return {
        "expected_draft_version": target["draft_version"],
        "expected_content_sha256": target["content_sha256"],
        "idempotency_key": key,
        **changes,
    }


def _ack(state, target, *, token="staff-a", body=None):
    return state.acks.post(
        f"/v1/schedules/confirmations/{target['confirmation_id']}/acknowledgements/me",
        headers=_auth(token),
        json=body if body is not None else _body(target),
    )


def _rows(state):
    return state.admin.execute(
        "SELECT * FROM schedule_participant_acknowledgements ORDER BY receipt_id"
    ).fetchall()


def test_get_never_acknowledges_and_explicit_current_self_post_returns_durable_exact_receipt(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    assert target["acknowledgement"] is None and len(target["own_shifts"]) == 1
    assert set(target["own_shifts"][0]) == {
        "assignment_id",
        "start_at",
        "end_at",
        "break_minutes",
        "role",
    }
    assert _read(state).status_code == 200 and _rows(state) == []
    result = _ack(state, target)
    assert result.status_code == 200, result.text
    receipt = result.json()
    assert receipt["confirmation_id"] == target["confirmation_id"]
    assert receipt["content_sha256"] == target["content_sha256"]
    assert _target(state)["acknowledgement"] == receipt
    (row,) = _rows(state)
    assert row["actor_id"] == _STAFF_A and str(row["store_id"]) == DB_STORE_A
    assert "actor_id" not in receipt and "membership_id" not in receipt


def test_response_loss_retry_restores_one_immutable_receipt_and_changed_command_is_denied(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    first = _ack(state, target)
    assert first.status_code == 200, first.text
    before = _rows(state)
    second = _ack(state, target)
    assert second.status_code == 200 and second.json() == first.json()
    changed = _ack(state, target, body=_body(target, expected_content_sha256="b" * 64))
    assert changed.status_code == 409, changed.text
    assert _rows(state) == before


@pytest.mark.parametrize(
    "token,store_id",
    [
        ("wrong-store", DB_STORE_A),
        ("wrong-tenant", DB_STORE_A),
        ("wrong-role", DB_STORE_A),
    ],
)
def test_current_wrong_scope_cannot_read_or_acknowledge_other_participant_publication(
    schedule_client, app_conn_factory, monkeypatch, token, store_id
):
    state = _published(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    assert _read(state, token=token, store_id=store_id).status_code == 403
    assert _ack(state, target, token=token).status_code in {403, 409}
    assert _rows(state) == []


def test_other_active_employee_does_not_gain_an_assignment_or_receipt_target(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    response = _read(state, token="staff-b")
    assert response.status_code == 200 and response.json()["items"] == []
    assert _ack(state, target, token="staff-b").status_code == 409
    assert _rows(state) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"actor_id": "other"},
        {"staff_id": "other"},
        {"acknowledged_at": "2026-01-01T00:00:00Z"},
        {"expected_draft_version": True},
        {"expected_draft_version": 0},
        {"expected_content_sha256": "wrong"},
        {"idempotency_key": " "},
    ],
)
def test_request_cannot_forge_actor_timestamp_or_invalid_version_fields(
    schedule_client, app_conn_factory, monkeypatch, changes
):
    state = _published(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    result = _ack(state, target, body=_body(target, **changes))
    assert result.status_code == 422, result.text
    assert _rows(state) == []


@pytest.mark.parametrize("stored", [False, True])
@pytest.mark.parametrize(
    "change",
    [
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id='staff-a'",
        "UPDATE staff SET employment_status='terminated' WHERE staff_id='staff-a'",
    ],
)
def test_revoked_employee_cannot_create_or_replay_acknowledgement(
    schedule_client, app_conn_factory, monkeypatch, change, stored
):
    state = _published(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    if stored:
        assert _ack(state, target).status_code == 200
    before = _rows(state)
    state.admin.execute(change)
    assert _ack(state, target).status_code == 403
    assert _read(state).status_code == 403
    assert _rows(state) == before


def test_tampered_published_own_row_is_not_acknowledged_as_approved_content(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    state.admin.execute("UPDATE shifts SET end_at=end_at+interval '10 minutes'")
    assert _ack(state, target).status_code == 409
    assert _read(state).status_code == 409
    assert _rows(state) == []


def test_receipt_is_self_only_rls_and_cannot_be_rewritten_or_deleted(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    assert _ack(state, target).status_code == 200
    before = _rows(state)
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, _STAFF_B, "staff").apply(conn)
        assert conn.execute("SELECT * FROM schedule_participant_acknowledgements").fetchall() == []
    for statement in (
        "UPDATE schedule_participant_acknowledgements SET acknowledged_at=now()",
        "DELETE FROM schedule_participant_acknowledgements",
    ):
        with pytest.raises(InsufficientPrivilege), app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, _STAFF_A, "staff").apply(conn)
            conn.execute(statement)
    assert _rows(state) == before


def _wait(future, event):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if event.wait(0.01):
            return
        if future.done():
            future.result()
            pytest.fail("real request ended before its observation barrier")
    pytest.fail("real request did not reach its observation barrier")


def _revoker(factory, authority, metadata, connected, changed, release=None):
    with factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        assert conn.execute(
            "SELECT current_user,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ).fetchone() == ("app", False, False)
        conn.execute("SELECT set_config('lock_timeout','8s',true)")
        metadata["pid"] = conn.info.backend_pid
        connected.set()
        if authority == "membership":
            result = conn.execute(
                "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s "
                "AND store_id=%s AND user_id=%s AND role='staff' AND status='active' RETURNING id",
                (DB_TENANT_A, DB_STORE_A, _STAFF_A),
            ).fetchall()
        else:
            result = conn.execute(
                "UPDATE staff SET employment_status='terminated' WHERE tenant_id=%s "
                "AND staff_id=%s AND employment_status='employed' RETURNING id",
                (DB_TENANT_A, _STAFF_A),
            ).fetchall()
        assert len(result) == 1
        changed.set()
        if release is not None:
            assert release.wait(10), "real revocation transaction was not released"
    metadata["committed"] = True


@pytest.mark.parametrize("authority", ["membership", "employment"])
@pytest.mark.parametrize(
    "order", ["revocation_commits_first", "revocation_holds_row", "receipt_locks_first"]
)
def test_actual_receipt_insert_and_authority_commit_orders_are_serialized(
    schedule_client,
    app_conn_factory,
    monkeypatch,
    authority,
    order,
):
    # The hook delegates every actual query and only pauses at the final authority
    # fence after the real uncommitted INSERT; no fabricated success or SQL errors.
    state = _published(schedule_client, app_conn_factory, monkeypatch)
    target = _target(state)
    original = type(state.receipts)._access
    reached, release, connected, changed, revoke_release = (Event() for _ in range(5))
    command_meta, revoke_meta = {}, {}

    def observe(cur, identity, store_id, *, hold=False):
        if not hold:
            return original(cur, identity, store_id, hold=False)
        (receipt,) = cur.execute(
            "SELECT receipt_id FROM schedule_participant_acknowledgements "
            "WHERE tenant_id=%s AND confirmation_id=%s AND actor_id=%s",
            (DB_TENANT_A, target["confirmation_id"], _STAFF_A),
        ).fetchall()
        command_meta.update(
            pid=cur.connection.info.backend_pid, inserted_id=str(receipt["receipt_id"])
        )
        if order == "receipt_locks_first":
            result = original(cur, identity, store_id, hold=True)
            reached.set()
            assert release.wait(10)
            return result
        reached.set()
        assert release.wait(10)
        try:
            return original(cur, identity, store_id, hold=True)
        except Exception as error:
            causes, states, seen = [error], set(), set()
            while causes:
                cause = causes.pop()
                if cause is None or id(cause) in seen:
                    continue
                seen.add(id(cause))
                if getattr(cause, "sqlstate", None):
                    states.add(cause.sqlstate)
                causes.extend((cause.__cause__, cause.__context__))
            command_meta["sqlstates"] = states
            raise

    monkeypatch.setattr(type(state.receipts), "_access", staticmethod(observe))
    with ThreadPoolExecutor(max_workers=2) as pool:
        command = pool.submit(_ack, state, target)
        revoker = None
        try:
            _wait(command, reached)
            assert _rows(state) == [], "uncommitted receipt must not be externally visible"
            revoker = pool.submit(
                _revoker,
                app_conn_factory,
                authority,
                revoke_meta,
                connected,
                changed,
                revoke_release if order == "revocation_holds_row" else None,
            )
            if order == "receipt_locks_first":
                _wait(revoker, connected)
                deadline = monotonic() + 5
                blocked = False
                while monotonic() < deadline:
                    if revoker.done():
                        revoker.result()
                        pytest.fail("revocation bypassed the final receipt authority lock")
                    edge = state.admin.execute(
                        "SELECT wait_event_type,%s=ANY(pg_blocking_pids(pid)) AS exact_blocker "
                        "FROM pg_stat_activity WHERE pid=%s",
                        (command_meta["pid"], revoke_meta["pid"]),
                    ).fetchone()
                    if edge and edge["wait_event_type"] == "Lock" and edge["exact_blocker"]:
                        blocked = True
                        break
                    sleep(0.01)
                assert blocked, "actual PG revoker-to-receipt blocking edge must be observed"
                release.set()
                response = command.result(timeout=8)
                assert response.status_code == 200, response.text
                revoker.result(timeout=8)
                (receipt,) = _rows(state)
                assert str(receipt["receipt_id"]) == command_meta["inserted_id"]
            elif order == "revocation_commits_first":
                revoker.result(timeout=8)
                assert revoke_meta["committed"]
                release.set()
                response = command.result(timeout=8)
                assert response.status_code == 403, response.text
                assert _rows(state) == []
            else:
                _wait(revoker, changed)
                assert not revoke_meta.get("committed")
                release.set()
                response = command.result(timeout=8)
                assert response.status_code == 409, response.text
                assert response.json()["detail"] == "schedule_acknowledgement_conflict"
                assert "55P03" in command_meta["sqlstates"]
                assert _rows(state) == []
                revoke_release.set()
                revoker.result(timeout=8)
        finally:
            release.set()
            revoke_release.set()
            command.result(timeout=10)
            if revoker is not None:
                revoker.result(timeout=10)
    # GET after a successful first commit must also recheck current membership;
    # that historical receipt remains immutable but cannot acknowledge another version.
    monkeypatch.setattr(type(state.receipts), "_access", staticmethod(original))
    assert _read(state).status_code == 403
