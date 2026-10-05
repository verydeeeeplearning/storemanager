"""Real receipt/approved-effect order, including the last-check commit window."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.outbox.aggregate_dispatch import AggregatePermanentDispatchError
from src.infrastructure.runtime.schedule_approval import build_schedule_aggregate_registry

from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_confirmation_visibility_pg import _snapshot
from test.integration.test_schedule_vacancy_authority_nowait_pg import _wait_for_event
from test.integration.test_schedule_vacancy_draft_binding_pg import _approved_with_request
from test.integration.test_schedule_vacancy_partial_response_pg import _partial
from test.integration.test_schedule_vacancy_response_authority_pg import _BeforeCommitConnection
from test.integration.test_schedule_vacancy_source_wait_pg import _observed_service, _post

pytestmark = [pytest.mark.integration, pytest.mark.security]


def _blocked_by(admin, future, connected, worker, blocker):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if future.done():
            future.result()
            pytest.fail("second writer completed before the actual cycle holder released")
        if connected.is_set():
            row = admin.execute(
                "SELECT wait_event_type,%s=ANY(pg_blocking_pids(pid)) AS by_first "
                "FROM pg_stat_activity WHERE pid=%s",
                (blocker, worker["pid"]),
            ).fetchone()
            if row and row["wait_event_type"] == "Lock" and row["by_first"]:
                return
        sleep(0.01)
    pytest.fail("actual shared cycle writer fence was not observed")


@pytest.mark.parametrize("first", ["reply", "approved_commit"])
def test_staff_reply_and_exact_approved_commit_hold_one_order_through_commit(
    schedule_client, app_conn_factory, first
):
    setup, vacancy = _approved_with_request(schedule_client, app_conn_factory)
    _client, admin, scope, _saga, claim, _original_spec, _preparation, _draft = setup
    before = _snapshot(admin)
    staged, release = Event(), Event()
    reply_base, reply_connected, reply_worker, _ = _observed_service(
        app_conn_factory, "reply-confirmation-order"
    )
    handler_connected, handler_worker = Event(), {}

    def pause(conn):
        staged.set()
        assert release.wait(12), "actual transaction commit barrier was not released"

    def handler_factory():
        conn = app_conn_factory()
        with conn.transaction():
            conn.execute(
                "SELECT set_config('application_name',%s,false),"
                "set_config('lock_timeout','10s',false)",
                (f"reply-confirmation-handler:{uuid4()}",),
            )
        handler_worker["pid"] = conn.info.backend_pid
        handler_connected.set()
        return _BeforeCommitConnection(conn, pause) if first == "approved_commit" else conn

    reply = (
        PostgresScheduleService(
            lambda: _BeforeCommitConnection(reply_base._connect(), pause), clock=reply_base._now
        )
        if first == "reply"
        else reply_base
    )
    spec = build_schedule_aggregate_registry(handler_factory).resolve(claim)
    assert spec is not None

    def reply_command():
        return _post(reply, vacancy, "responses", _partial(key=f"reply-order:{uuid4()}"))

    def commit_command():
        return spec.handler(claim, scope)

    commands = {"reply": reply_command, "approved_commit": commit_command}
    second = "approved_commit" if first == "reply" else "reply"
    with ThreadPoolExecutor(max_workers=2) as pool:
        first_future = pool.submit(commands[first])
        second_future = None
        try:
            _wait_for_event(first_future, staged, "actual first writer before commit")
            assert _snapshot(admin) == before
            second_future = pool.submit(commands[second])
            second_connected, second_worker, first_worker = (
                (handler_connected, handler_worker, reply_worker)
                if first == "reply"
                else (reply_connected, reply_worker, handler_worker)
            )
            _blocked_by(admin, second_future, second_connected, second_worker, first_worker["pid"])
            assert _snapshot(admin) == before
        finally:
            release.set()
        first_result = first_future.result(timeout=10)
        assert second_future is not None
        if first == "reply":
            assert first_result.status_code == 201, first_result.text
            with pytest.raises(AggregatePermanentDispatchError, match="inputs changed"):
                second_future.result(timeout=10)
            assert _snapshot(admin) == before
        else:
            assert first_result.startswith("state:schedule_confirmations:")
            second_result = second_future.result(timeout=10)
            assert second_result.status_code == 201, second_result.text
            after = _snapshot(admin)
            assert len(after["schedule_confirmations"]) == len(before["schedule_confirmations"]) + 1
            assert len(after["shifts"]) == len(before["shifts"]) + 1
            assert after["notification_deliveries"] == before["notification_deliveries"]
