"""U08 final authority fence: eight authored, unexecuted actual PG schedules.

Delegate-only hooks observe the existing projector and final self-access call.
The real API/SQL/app transactions must establish any RED; startup/import/setup
failures are not authority race evidence. No Phase2 queued acceptance/Store gate.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_schedule_api_pg import _STAFF_B
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_vacancy_admission_pg import _case_in_state, _ready_vacancy
from test.integration.test_schedule_vacancy_authority_wait_pg import (
    _EFFECT_TABLES,
    _case_metadata,
    _has_current_authority,
    _require_app_connection,
    _snapshot,
)
from test.integration.test_schedule_vacancy_source_wait_pg import (
    _observed_service,
    _own_artifact_metadata,
    _post,
    _source_case_snapshot,
)

pytestmark = pytest.mark.integration

_OPERATIONS = ("withdrawals", "objections")
_AUTHORITY_ROWS = ("membership", "employment")


def _wait_for_event(future, event, label):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if event.wait(0.01):
            return
        if future.done():
            future.result()  # Surface actual app/setup/SQL errors before a barrier failure.
            pytest.fail(f"actual {label} ended before its transparent barrier")
    pytest.fail(f"actual {label} did not reach its transparent barrier")


def _sqlstates(error):
    """Observe native causes without synthesizing a DB error or reading its message."""
    pending, seen, result = [error], set(), set()
    while pending:
        current = pending.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        state = getattr(current, "sqlstate", None)
        if state:
            result.add(state)
        pending.extend((current.__cause__, current.__context__))
    return tuple(sorted(result))


def _prepare(schedule_client, app_conn_factory, make_approval):
    _client, admin = schedule_client
    vacancy, original_response = _ready_vacancy(schedule_client)
    current = _case_in_state(admin, app_conn_factory, make_approval, vacancy, CaseLifecycle.PLANNED)
    assert (
        original_response is not None and original_response["artifact_kind"] == "candidate_response"
    )
    assert current.lifecycle is CaseLifecycle.PLANNED
    assert _has_current_authority(admin)
    before = _snapshot(admin, vacancy)
    scoped_before = _source_case_snapshot(admin, vacancy)
    old_case = _case_metadata(admin, current.case_id)
    return admin, vacancy, original_response, current, before, scoped_before, old_case


def _body(operation, key, vacancy):
    command = {"reason": "synthetic final authority fence", "idempotency_key": key}
    if operation == "objections":
        command["evidence_refs"] = [f"schedule-vacancy:{vacancy}"]
    return command


def _transparent_gates(
    monkeypatch, service, worker, vacancy, key, current, scoped_before, schedule
):
    before_final, after_final, release = Event(), Event(), Event()
    state = {}
    project = service._case_projector.transition_in_transaction
    self_access = PostgresScheduleService._self_access

    def observed_projector(cur, *args, **kwargs):
        case = project(cur, *args, **kwargs)
        assert case.case_id == current.case_id and case.version == current.version + 1
        assert case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
        assert cur.connection.info.backend_pid == worker["pid"]
        tenant = cur.execute("SELECT current_setting('app.tenant_id',true) tenant").fetchone()
        assert tenant["tenant"] == DB_TENANT_A
        state["command_pid"] = cur.connection.info.backend_pid
        state["command_txid"] = cur.execute("SELECT txid_current() txid").fetchone()["txid"]
        state["cur"] = cur
        state["staged"] = _source_case_snapshot(cur, vacancy, require_tenant_guc=True)
        state["artifact"] = _own_artifact_metadata(cur, vacancy, key)
        assert state["artifact"] is not None
        assert len(state["staged"]["artifacts"]) == len(scoped_before["artifacts"]) + 1
        assert set(scoped_before["artifacts"]).issubset(state["staged"]["artifacts"])
        assert (
            len(state["staged"]["manager_case_events"])
            == len(scoped_before["manager_case_events"]) + 1
        )
        assert set(scoped_before["manager_case_links"]).issubset(
            state["staged"]["manager_case_links"]
        )
        return case

    def observed_self_access(cur, identity, store_id, *args, **kwargs):
        final = state.get("cur") is cur
        if not final:
            return self_access(cur, identity, store_id, *args, **kwargs)
        assert identity.tenant_id == DB_TENANT_A and identity.actor_id == _STAFF_B
        assert identity.role == "staff" and identity.store_id == store_id == DB_STORE_A
        assert cur.connection.info.backend_pid == state["command_pid"]
        assert cur.execute("SELECT txid_current() txid").fetchone()["txid"] == state["command_txid"]
        assert not before_final.is_set(), "one command must reach one final authority check"
        before_final.set()
        if schedule == "authority-row-held-first":
            assert release.wait(12), "final-check entry barrier was not released"
        try:
            result = self_access(cur, identity, store_id, *args, **kwargs)
        except BaseException as error:
            state["final_sqlstates"] = _sqlstates(error)
            raise
        state["final_delegate_succeeded"] = True
        after_final.set()
        if schedule == "final-first":
            assert release.wait(12), "final-check exit barrier was not released"
        return result

    monkeypatch.setattr(service._case_projector, "transition_in_transaction", observed_projector)
    monkeypatch.setattr(PostgresScheduleService, "_self_access", staticmethod(observed_self_access))
    return state, before_final, after_final, release


def _revoker(
    app_conn_factory,
    authority_row,
    namespace,
    state,
    connected,
    locked,
    release=None,
    command_probe=None,
):
    """Actual incompatible row UPDATE, existing app privilege and tenant GUC only."""
    with app_conn_factory() as conn:
        with conn.transaction():
            _require_app_connection(conn)
            conn.execute(
                "SELECT set_config('application_name',%s,false),"
                "set_config('statement_timeout','12s',false),"
                "set_config('lock_timeout','10s',false)",
                (namespace,),
            )
        with conn.transaction():
            GucTenantScope(DB_TENANT_A).apply(conn)
            assert conn.execute("SELECT current_setting('app.tenant_id',true)").fetchone() == (
                DB_TENANT_A,
            )
            state["pid"] = conn.info.backend_pid
            state["txid"] = conn.execute("SELECT txid_current()").fetchone()[0]
            connected.set()
            if authority_row == "membership":
                changed = conn.execute(
                    "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s "
                    "AND store_id=%s AND user_id=%s AND role='staff' AND status='active' "
                    "RETURNING id",
                    (DB_TENANT_A, DB_STORE_A, _STAFF_B),
                ).fetchall()
            else:
                assert authority_row == "employment"
                changed = conn.execute(
                    "UPDATE staff SET employment_status='terminated' WHERE tenant_id=%s "
                    "AND staff_id=%s AND employment_status='employed' RETURNING id",
                    (DB_TENANT_A, _STAFF_B),
                ).fetchall()
            assert len(changed) == 1, "fixture must have one exact current authority row"
            if command_probe is not None:
                # Plain RC metadata visibility, after the UPDATE unblocks but before R commits.
                # The source and Case were observed in B's same cur/Tx above; seeing both
                # now proves B committed before this still-open R transaction.
                artifact, vacancy, key, case_id, next_version = command_probe
                visible = conn.execute(
                    "SELECT artifact.id::text,artifact.payload_hash,c.version,c.lifecycle "
                    "FROM schedule_vacancy_artifacts artifact JOIN manager_cases c "
                    "ON c.tenant_id=artifact.tenant_id AND c.store_id=artifact.store_id "
                    "WHERE artifact.tenant_id=%s AND artifact.store_id=%s "
                    "AND artifact.vacancy_id=%s AND artifact.subject_staff_id=%s "
                    "AND artifact.idempotency_key=%s AND artifact.id=%s AND c.case_id=%s",
                    (DB_TENANT_A, DB_STORE_A, vacancy, _STAFF_B, key, artifact["id"], case_id),
                ).fetchone()
                state["command_committed_before_revoker_commit"] = visible == (
                    str(artifact["id"]),
                    artifact["payload_hash"],
                    next_version,
                    CaseLifecycle.NEEDS_TAKEOVER.value,
                )
            locked.set()
            if release is not None:
                assert release.wait(12), "authority-row holder barrier was not released"
        state["committed"] = True  # Set only after the actual transaction context commits.
    return state["pid"]


def _observe_revoker_edge_or_commit(admin, revoker, connected, state, command_pid, namespace):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if revoker.done():
            revoker.result()  # An UPDATE/setup error is not a baseline authority counterexample.
            assert state.get("committed") is True
            return False
        if connected.is_set():
            assert state["pid"] not in {command_pid, admin.info.backend_pid}
            row = admin.execute(
                "SELECT pid,wait_event_type,wait_event,"
                "%s=ANY(pg_blocking_pids(pid)) blocked_by_command "
                "FROM pg_stat_activity WHERE pid=%s AND application_name=%s",
                (command_pid, state["pid"], namespace),
            ).fetchone()
            if row and row["wait_event_type"] == "Lock" and row["blocked_by_command"]:
                assert row["wait_event"] is not None
                state["blocker_pid"] = command_pid
                return True
        sleep(0.01)
    pytest.fail("neither actual revoker-to-command blocking nor revoker commit was observed")


def _success_and_original_binding(result, operation, original_response, command, state):
    assert result.status_code == 201, "actual self command must return its canonical receipt"
    receipt = result.json()
    assert receipt["id"] == str(state["artifact"]["id"])
    assert receipt["payload_hash"] == state["artifact"]["payload_hash"]
    assert receipt["payload_hash"] == canonical_payload_hash(receipt["payload"])
    assert receipt["subject_staff_id"] == _STAFF_B
    assert (
        receipt["approval_contract"] == "NONE" and receipt["effect_capability"] == "PROPOSAL_ONLY"
    )
    assert receipt["external_effect_count"] == 0
    assert canonical_payload_hash(
        {"reason": receipt["payload"]["reason"]}
    ) == canonical_payload_hash({"reason": command["reason"]})
    if operation == "withdrawals":
        assert receipt["artifact_kind"] == "withdrawal" and receipt["risk_tier"] == "R1"
        assert receipt["payload"]["withdrawn_response_id"] == original_response["id"]
        assert state["artifact"]["withdrawn_response_id"] == original_response["id"]
    else:
        assert receipt["artifact_kind"] == "employee_objection" and receipt["risk_tier"] == "R2"
        assert canonical_payload_hash(
            {"evidence_refs": receipt["payload"]["evidence_refs"]}
        ) == canonical_payload_hash({"evidence_refs": command["evidence_refs"]})
    assert receipt["payload"]["review_required"] is True


@pytest.mark.parametrize("authority_row", _AUTHORITY_ROWS)
@pytest.mark.parametrize("operation", _OPERATIONS)
def test_final_authority_success_holds_actual_row_until_command_commit(
    schedule_client,
    app_conn_factory,
    make_approval,
    monkeypatch,
    record_property,
    operation,
    authority_row,
):
    admin, vacancy, original_response, current, before, scoped_before, old_case = _prepare(
        schedule_client, app_conn_factory, make_approval
    )
    key = f"u08-final-first:{uuid4()}"
    service, connected, worker, _namespace = _observed_service(app_conn_factory, "final-first")
    command_body = _body(operation, key, vacancy)
    state, _before_final, after_final, command_release = _transparent_gates(
        monkeypatch, service, worker, vacancy, key, current, scoped_before, "final-first"
    )
    revoker_state, revoker_connected, revoker_locked = {}, Event(), Event()
    revoker_namespace = f"u08-nowait-revoker:{uuid4()}"
    blocked, authority_lost_before_command = None, False
    with ThreadPoolExecutor(max_workers=2) as pool:
        command = pool.submit(_post, service, vacancy, operation, command_body)
        revoker = None
        try:
            _wait_for_event(command, after_final, "successful final self-access")
            assert connected.is_set() and state["final_delegate_succeeded"] is True
            assert _snapshot(admin, vacancy) == before, "command is still wholly uncommitted"
            revoker = pool.submit(
                _revoker,
                app_conn_factory,
                authority_row,
                revoker_namespace,
                revoker_state,
                revoker_connected,
                revoker_locked,
                command_probe=(
                    state["artifact"],
                    vacancy,
                    key,
                    current.case_id,
                    current.version + 1,
                ),
            )
            blocked = _observe_revoker_edge_or_commit(
                admin,
                revoker,
                revoker_connected,
                revoker_state,
                state["command_pid"],
                revoker_namespace,
            )
            if not blocked:
                assert not command.done() and revoker_state["committed"] is True
                authority_lost_before_command = not _has_current_authority(admin)
                assert authority_lost_before_command
            else:
                assert not revoker_locked.is_set() and not revoker_state.get("committed", False)
                assert _has_current_authority(admin)
        finally:
            command_release.set()
        result = command.result(timeout=10)
        assert revoker is not None
        revoker.result(timeout=10)
    assert revoker_state["pid"] != state["command_pid"]
    assert revoker_state["txid"] != state["command_txid"] and revoker_state["committed"] is True
    assert not _has_current_authority(admin)
    _success_and_original_binding(result, operation, original_response, command_body, state)
    assert _source_case_snapshot(admin, vacancy) == state["staged"]
    after = _snapshot(admin, vacancy)
    assert len(after["artifacts"]) == len(before["artifacts"]) + 1
    assert set(before["artifacts"]).issubset(after["artifacts"])
    for table in _EFFECT_TABLES:
        assert after[table] == before[table], table
    actual = _case_metadata(admin, current.case_id)
    assert actual["version"] == old_case["version"] + 1
    assert actual["lifecycle"] == CaseLifecycle.NEEDS_TAKEOVER.value
    record_property("schedule", "final-first")
    record_property("authority_row", authority_row)
    record_property("revoker_blocked_by_command", blocked)
    record_property("command201_after_observed_revoker_commit", authority_lost_before_command)
    record_property(
        "command_commit_visible_before_revoker_commit",
        revoker_state["command_committed_before_revoker_commit"],
    )
    assert blocked is True, (
        "observed baseline revoker commit-before-command201 lacks final row fence"
    )
    assert revoker_state["command_committed_before_revoker_commit"] is True


@pytest.mark.parametrize("authority_row", _AUTHORITY_ROWS)
@pytest.mark.parametrize("operation", _OPERATIONS)
def test_incompatible_authority_row_first_requires_exact_nowait_conflict_and_atomic_rollback(
    schedule_client,
    app_conn_factory,
    make_approval,
    monkeypatch,
    record_property,
    operation,
    authority_row,
):
    admin, vacancy, original_response, current, before, scoped_before, old_case = _prepare(
        schedule_client, app_conn_factory, make_approval
    )
    key = f"u08-row-first:{uuid4()}"
    service, connected, worker, _namespace = _observed_service(app_conn_factory, "row-first")
    command_body = _body(operation, key, vacancy)
    state, before_final, after_final, command_release = _transparent_gates(
        monkeypatch,
        service,
        worker,
        vacancy,
        key,
        current,
        scoped_before,
        "authority-row-held-first",
    )
    revoker_state, revoker_connected, revoker_locked, revoker_release = (
        {},
        Event(),
        Event(),
        Event(),
    )
    namespace = f"u08-nowait-row-holder:{uuid4()}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        command = pool.submit(_post, service, vacancy, operation, command_body)
        revoker = None
        try:
            _wait_for_event(command, before_final, "final self-access entry")
            assert connected.is_set() and not after_final.is_set()
            assert _snapshot(admin, vacancy) == before
            revoker = pool.submit(
                _revoker,
                app_conn_factory,
                authority_row,
                namespace,
                revoker_state,
                revoker_connected,
                revoker_locked,
                revoker_release,
            )
            _wait_for_event(revoker, revoker_locked, "incompatible authority row UPDATE")
            assert revoker_connected.is_set() and revoker_state["pid"] not in {
                state["command_pid"],
                admin.info.backend_pid,
            }
            assert revoker_state["txid"] != state["command_txid"]
            assert not revoker_state.get("committed", False) and _has_current_authority(admin)
            command_release.set()
            result = command.result(timeout=5)  # R still owns the UPDATE until the finally block.
            assert not revoker.done() and not revoker_release.is_set()
            observed_after = _snapshot(admin, vacancy)
            if result.status_code == 201:
                # A baseline counterexample must still be the real canonical command,
                # not an unrelated API/setup success with the same status.
                _success_and_original_binding(
                    result, operation, original_response, command_body, state
                )
                assert _source_case_snapshot(admin, vacancy) == state["staged"]
                assert len(observed_after["artifacts"]) == len(before["artifacts"]) + 1
                assert set(before["artifacts"]).issubset(observed_after["artifacts"])
            record_property("schedule", "authority-row-held-first")
            record_property("authority_row", authority_row)
            record_property("command_status_with_incompatible_row_held", result.status_code)
            record_property(
                "final55P03_cause_observed", "55P03" in state.get("final_sqlstates", ())
            )
            record_property("source_case_rollback_observed", observed_after == before)
        finally:
            command_release.set()
            revoker_release.set()
        command.result(timeout=10)
        assert revoker is not None
        revoker.result(timeout=10)
    assert revoker_state["committed"] is True and not _has_current_authority(admin)
    assert result.status_code == 409, (
        "baseline command201 with incompatible UPDATE held is not NOWAIT"
    )
    assert result.json() == {"detail": "schedule_version_conflict"}
    assert state.get("final_sqlstates") == ("55P03",), "409 must originate from actual final55P03"
    assert not state.get("final_delegate_succeeded", False) and not after_final.is_set()
    assert observed_after == before
    assert _snapshot(admin, vacancy) == before
    assert _case_metadata(admin, current.case_id) == old_case
