"""Actual new reply/authority commit ordering on the existing synthetic app role."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.infrastructure.api.schedules import PostgresScheduleService

from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_vacancy_admission_pg import _ready_vacancy
from test.integration.test_schedule_vacancy_authority_nowait_pg import (
    _revoker,
    _sqlstates,
    _wait_for_event,
)
from test.integration.test_schedule_vacancy_authority_wait_pg import (
    _has_current_authority,
    _snapshot,
)
from test.integration.test_schedule_vacancy_source_wait_pg import (
    _observed_service,
    _own_artifact_metadata,
    _post,
    _require_receipt,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]
_VALUES = ("available", "partially_available", "unavailable", "question")
_ROWS = ("membership", "employment")


def _reply_body(value, key):
    return {
        "response": value,
        "idempotency_key": key,
        **(
            {
                "available_windows": [
                    {"start_at": "2026-07-15T01:00:00Z", "end_at": "2026-07-15T08:00:00Z"}
                ]
            }
            if value == "partially_available"
            else {}
        ),
    }


def _original_fixture(schedule_client):
    _client, admin = schedule_client
    vacancy, _ = _ready_vacancy(schedule_client, response=None)
    assert _has_current_authority(admin)
    return admin, vacancy, _snapshot(admin, vacancy)


def _observe_new_reply(service, monkeypatch, worker, vacancy, key):
    original = PostgresScheduleService._insert_artifact
    staged, release, state = Event(), Event(), {}

    def observe(cur, identity, **kwargs):
        result = original(cur, identity, **kwargs)
        if kwargs["idempotency_key"] == key:
            assert cur.connection.info.backend_pid == worker["pid"]
            assert kwargs["artifact_kind"] == "candidate_response"
            state["cur"] = cur
            state["pid"] = worker["pid"]
            state["artifact"] = _own_artifact_metadata(cur, vacancy, key)
            assert state["artifact"] is not None
            staged.set()
            assert release.wait(12), "new response staging barrier not released"
        return result

    monkeypatch.setattr(service, "_insert_artifact", observe)
    self_access = PostgresScheduleService._self_access

    def observe_authority(cur, identity, store_id, **kwargs):
        try:
            result = self_access(cur, identity, store_id, **kwargs)
        except BaseException as error:
            if cur is state.get("cur"):
                state["sqlstates"] = _sqlstates(error)
            raise
        if cur is state.get("cur"):
            state["held"] = kwargs.get("hold_authority_until_commit") is True
        return result

    monkeypatch.setattr(service, "_self_access", observe_authority)
    return staged, release, state


@pytest.mark.parametrize("value", _VALUES)
@pytest.mark.parametrize("authority_row", _ROWS)
def test_response_row_holder_first_has_native_nowait_409_and_no_receipt(
    schedule_client,
    app_conn_factory,
    monkeypatch,
    value,
    authority_row,
    record_property,
):
    admin, vacancy, before = _original_fixture(schedule_client)
    service, connected, worker, _ = _observed_service(app_conn_factory, "response-row-first")
    key = f"candidate-response-row-first:{uuid4()}"
    staged, command_release, state = _observe_new_reply(service, monkeypatch, worker, vacancy, key)
    revoker_state, revoker_connected, revoker_locked, revoker_release = (
        {},
        Event(),
        Event(),
        Event(),
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        command = pool.submit(_post, service, vacancy, "responses", _reply_body(value, key))
        revoker = None
        try:
            _wait_for_event(command, staged, "actual candidate response staged")
            assert connected.is_set() and _snapshot(admin, vacancy) == before
            revoker = pool.submit(
                _revoker,
                app_conn_factory,
                authority_row,
                f"response-row-holder:{uuid4()}",
                revoker_state,
                revoker_connected,
                revoker_locked,
                revoker_release,
            )
            _wait_for_event(revoker, revoker_locked, "actual incompatible authority UPDATE")
            assert not revoker_state.get("committed", False) and _has_current_authority(admin)
            command_release.set()
            result = command.result(timeout=5)
            assert not revoker.done() and not revoker_release.is_set()
            after = _snapshot(admin, vacancy)
            record_property("actual_status_while_authority_row_held", result.status_code)
            record_property("native55P03_observed", state.get("sqlstates") == ("55P03",))
            if result.status_code == 201:
                _require_receipt(result, "candidate_response")
        finally:
            command_release.set()
            revoker_release.set()
        command.result(timeout=10)
        assert revoker is not None
        revoker.result(timeout=10)
    assert not _has_current_authority(admin)
    assert result.status_code == 409, "receipt must not commit while current authority is changing"
    assert result.json() == {"detail": "schedule_version_conflict"}
    assert state.get("sqlstates") == ("55P03",)
    assert after == before and _snapshot(admin, vacancy) == before


def _blocking_or_update(admin, future, connected, state, locked, command_pid, namespace):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if future.done():
            future.result()
            raise AssertionError("revoker ended before its controlled commit boundary")
        if locked.is_set():
            return False
        if connected.is_set():
            row = admin.execute(
                "SELECT wait_event_type,%s=ANY(pg_blocking_pids(pid)) AS by_reply "
                "FROM pg_stat_activity WHERE pid=%s AND application_name=%s",
                (command_pid, state["pid"], namespace),
            ).fetchone()
            if row and row["wait_event_type"] == "Lock" and row["by_reply"]:
                return True
        sleep(0.01)
    raise AssertionError("neither actual reply fence nor revocation UPDATE observed")


class _BeforeCommitConnection:
    """Observe the real transaction after its last statement, without replacing SQL."""

    def __init__(self, conn, before_commit):
        self._conn, self._before_commit = conn, before_commit

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def __enter__(self):
        self._conn.__enter__()
        return self

    def __exit__(self, *args):
        return self._conn.__exit__(*args)

    @contextmanager
    def transaction(self):
        with self._conn.transaction():
            yield
            self._before_commit(self._conn)


@pytest.mark.parametrize("value", _VALUES)
@pytest.mark.parametrize("authority_row", _ROWS)
def test_response_last_check_first_holds_authority_through_actual_receipt_commit(
    schedule_client,
    app_conn_factory,
    value,
    authority_row,
    record_property,
):
    admin, vacancy, before = _original_fixture(schedule_client)
    base, connected, worker, _ = _observed_service(app_conn_factory, "response-last-check-first")
    key = f"candidate-response-last-first:{uuid4()}"
    ready, command_release, state = Event(), Event(), {}

    def before_commit(conn):
        assert conn.info.backend_pid == worker["pid"]
        with conn.cursor(row_factory=dict_row) as cur:
            state["artifact"] = _own_artifact_metadata(cur, vacancy, key)
            assert state["artifact"] is not None
        state["pid"] = conn.info.backend_pid
        ready.set()
        assert command_release.wait(12), "actual new response commit barrier not released"

    service = PostgresScheduleService(
        lambda: _BeforeCommitConnection(base._connect(), before_commit), clock=base._now
    )
    revoker_state, revoker_connected, revoker_locked, revoker_release = (
        {},
        Event(),
        Event(),
        Event(),
    )
    namespace = f"candidate-response-revoker:{uuid4()}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        command = pool.submit(_post, service, vacancy, "responses", _reply_body(value, key))
        revoker = None
        try:
            _wait_for_event(command, ready, "actual response before commit")
            assert connected.is_set() and _snapshot(admin, vacancy) == before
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
            blocked = _blocking_or_update(
                admin,
                revoker,
                revoker_connected,
                revoker_state,
                revoker_locked,
                state["pid"],
                namespace,
            )
            if not blocked:
                # Baseline must show the real revocation commits while reply remains paused.
                _wait_for_event(revoker, revoker_locked, "baseline revocation UPDATE")
                revoker_release.set()
                revoker.result(timeout=5)
                assert not _has_current_authority(admin) and not command.done()
            command_release.set()
            result = command.result(timeout=5)
            receipt = _require_receipt(result, "candidate_response")
            _wait_for_event(revoker, revoker_locked, "revocation UPDATE after reply commit")
            visible = _own_artifact_metadata(admin, vacancy, key)
            assert visible is not None and str(visible["id"]) == receipt["id"]
            if blocked:
                assert not revoker_state.get("committed", False) and _has_current_authority(admin)
            record_property("revoker_blocked_by_reply", blocked)
        finally:
            command_release.set()
            revoker_release.set()
        command.result(timeout=10)
        assert revoker is not None
        revoker.result(timeout=10)
    assert blocked is True, "actual revocation must wait until new candidate receipt commits"
    assert revoker_state.get("committed") is True and not _has_current_authority(admin)
    after = _snapshot(admin, vacancy)
    for table in before:
        if table == "artifacts":
            assert len(after[table]) == len(before[table]) + 1
        elif value == "partially_available" and table.startswith("manager_case"):
            # Partial intent deliberately creates the common Case in this transaction.
            assert before[table] == ()
            assert (
                len(after[table])
                == {"manager_cases": 1, "manager_case_events": 2, "manager_case_links": 4}[table]
            )
        else:
            assert after[table] == before[table], table
    if value == "partially_available":
        row = admin.execute(
            "SELECT lifecycle,version,run_refs,approval_refs,outbox_refs,receipt_refs "
            "FROM manager_cases WHERE source_ref=%s",
            (f"schedule-vacancy:{vacancy}",),
        ).fetchone()
        assert row is not None and row["lifecycle"] == "assessing" and row["version"] == 2
        assert not any(
            row[field] for field in ("run_refs", "approval_refs", "outbox_refs", "receipt_refs")
        )
