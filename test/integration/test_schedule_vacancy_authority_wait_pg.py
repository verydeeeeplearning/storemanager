"""U08 R1: current employee authority after a real production Case-lock wait.

Authored only for the parent's sole PG session; the author has not imported,
collected or executed this file. Both legal Case states use the actual employee
withdrawal/objection APIs, app-role SQL and production projector. This is an authority race,
not a proposed Case-first locking/deadlock test or full U08 acceptance.

Observation is restricted to backend/lock metadata and database-side row digests.
No query text, SQL logs, private conversation bodies or stored payloads are read
back. Digests below are equality probes, never product hashes or authority.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.api.main import create_app
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_schedule_api_pg import _NOW, _STAFF_B, _auth
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_vacancy_admission_pg import _case_in_state, _ready_vacancy

pytestmark = pytest.mark.integration

_SELF = ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_A)
_LEGAL_STATES = (CaseLifecycle.ASSESSING, CaseLifecycle.PLANNED)
_AUTHORITY_CHANGES = ("revoked", "transferred", "employment_ended", "preserved")
_EFFECT_TABLES = (
    "approval_requests",
    "graph_runs",
    "graph_resumes",
    "outbox",
    "driver_calls",
    "approved_action_steps",
    "shifts",
)
_CASE_TABLES = ("manager_cases", "manager_case_events", "manager_case_links")


def _snapshot(admin, vacancy):
    """Compare all original rows without fetching their payload/private columns."""
    result = {}
    # Identifiers are this fixed test-owned allowlist, never command input.
    for table in (*_CASE_TABLES, *_EFFECT_TABLES):
        rows = admin.execute(
            f"SELECT md5(to_jsonb(snapshot_row)::text) AS digest "
            f"FROM {table} AS snapshot_row WHERE tenant_id=%s ORDER BY digest",
            (DB_TENANT_A,),
        ).fetchall()
        result[table] = tuple(row["digest"] for row in rows)
    result["vacancy"] = tuple(
        row["digest"]
        for row in admin.execute(
            "SELECT md5(to_jsonb(snapshot_row)::text) AS digest "
            "FROM schedule_vacancies AS snapshot_row WHERE tenant_id=%s AND id=%s",
            (DB_TENANT_A, vacancy),
        ).fetchall()
    )
    result["artifacts"] = tuple(
        (str(row["id"]), row["digest"])
        for row in admin.execute(
            "SELECT id,md5(to_jsonb(snapshot_row)::text) AS digest "
            "FROM schedule_vacancy_artifacts AS snapshot_row "
            "WHERE tenant_id=%s AND vacancy_id=%s ORDER BY id",
            (DB_TENANT_A, vacancy),
        ).fetchall()
    )
    return result


def _case_metadata(admin, case_id):
    return admin.execute(
        "SELECT lifecycle,version,run_refs,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND store_id=%s AND case_id=%s",
        (DB_TENANT_A, DB_STORE_A, case_id),
    ).fetchone()


def _require_app_connection(conn):
    # app_conn_factory uses psycopg's default tuple rows, unlike pg_admin.
    role, superuser, bypass = conn.execute(
        "SELECT current_user,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
    ).fetchone()
    assert role == "app" and not superuser and not bypass
    assert conn.execute("SHOW transaction_isolation").fetchone() == ("read committed",)


def _wait_for_case_block(admin, future, connected, worker, blocker_pid, namespace):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if future.done():
            # Propagate factory, app startup and API exceptions, rather than
            # misreporting them as an unobserved connection or lock timeout.
            future.result()
            pytest.fail("employee POST finished before its Case-lock wait was observed")
        if connected.is_set():
            row = admin.execute(
                "SELECT pid,wait_event_type,wait_event,"
                "%s=ANY(pg_blocking_pids(pid)) AS blocked_by_case "
                "FROM pg_stat_activity WHERE pid=%s AND application_name=%s",
                (blocker_pid, worker["pid"], namespace),
            ).fetchone()
            if (
                row is not None
                and row["wait_event_type"] == "Lock"
                and row["wait_event"] is not None
                and row["blocked_by_case"]
            ):
                return
        sleep(0.01)
    pytest.fail("actual app employee POST did not wait on the scoped Case blocker")


def _change_authority(admin_conn_factory, change, transfer_store, *, occupied_pids):
    """Commit the current employee change on a separate admin connection."""
    with admin_conn_factory() as revoker:
        revoker.autocommit = True
        assert revoker.info.backend_pid not in occupied_pids
        with revoker.transaction():
            revoker.execute("SET LOCAL lock_timeout='2s'")
            revoker.execute("SET LOCAL statement_timeout='3s'")
            if change == "revoked":
                changed = revoker.execute(
                    "UPDATE tenant_memberships SET status='revoked' "
                    "WHERE tenant_id=%s AND store_id=%s AND user_id=%s "
                    "AND role='staff' AND status='active' RETURNING id",
                    (DB_TENANT_A, DB_STORE_A, _STAFF_B),
                ).fetchall()
            elif change == "transferred":
                changed = revoker.execute(
                    "UPDATE tenant_memberships SET store_id=%s "
                    "WHERE tenant_id=%s AND store_id=%s AND user_id=%s "
                    "AND role='staff' AND status='active' RETURNING id",
                    (transfer_store, DB_TENANT_A, DB_STORE_A, _STAFF_B),
                ).fetchall()
            else:
                assert change == "employment_ended"
                changed = revoker.execute(
                    "UPDATE staff SET employment_status='terminated' "
                    "WHERE tenant_id=%s AND staff_id=%s "
                    "AND employment_status='employed' RETURNING id",
                    (DB_TENANT_A, _STAFF_B),
                ).fetchall()
            assert len(changed) == 1
        # The explicit transaction has committed before this function returns.


def _has_current_authority(admin):
    return admin.execute(
        "SELECT EXISTS(SELECT 1 FROM tenant_memberships membership JOIN staff "
        "ON staff.tenant_id=membership.tenant_id AND staff.staff_id=membership.user_id "
        "WHERE membership.tenant_id=%s AND membership.store_id=%s "
        "AND membership.user_id=%s AND membership.role='staff' "
        "AND membership.status='active' AND staff.employment_status='employed') AS allowed",
        (DB_TENANT_A, DB_STORE_A, _STAFF_B),
    ).fetchone()["allowed"]


@pytest.mark.parametrize("lifecycle", _LEGAL_STATES, ids=lambda state: state.value)
@pytest.mark.parametrize("authority_change", _AUTHORITY_CHANGES)
@pytest.mark.parametrize("operation", ("withdrawal", "objection"))
def test_employee_self_command_rechecks_current_authority_after_actual_case_wait(
    schedule_client,
    app_conn_factory,
    admin_conn_factory,
    make_approval,
    lifecycle,
    authority_change,
    operation,
):
    _setup_client, admin = schedule_client
    vacancy, original_response = _ready_vacancy(schedule_client)
    current = _case_in_state(admin, app_conn_factory, make_approval, vacancy, lifecycle)
    assert original_response is not None and current.lifecycle is lifecycle
    transfer_store = str(uuid4())
    if authority_change == "transferred":
        admin.execute(
            "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'synthetic R1 transfer')",
            (transfer_store, DB_TENANT_A),
        )
    before = _snapshot(admin, vacancy)
    old_case = _case_metadata(admin, current.case_id)
    assert _has_current_authority(admin)
    namespace = f"u08-r1:{uuid4()}"
    command_key = f"u08-r1:{operation}:{uuid4()}"
    command_body = {
        "reason": f"synthetic R1 {operation}",
        "idempotency_key": command_key,
    }
    if operation == "objection":
        command_body["evidence_refs"] = [f"schedule-vacancy:{vacancy}"]
    connected = Event()
    worker = {}

    def observed_app_factory():
        conn = app_conn_factory()
        try:
            with conn.transaction():
                _require_app_connection(conn)
                conn.execute(
                    "SELECT set_config('application_name',%s,false),"
                    "set_config('statement_timeout','12s',false),"
                    "set_config('lock_timeout','10s',false)",
                    (namespace,),
                )
            assert not worker, "one self command must use its single actual source transaction"
            worker["pid"] = conn.info.backend_pid
            connected.set()
            return conn
        except BaseException:
            conn.close()
            raise

    def employee_post():
        service = PostgresScheduleService(observed_app_factory, clock=lambda: _NOW)
        identities = {"staff-b": _SELF}
        # Keep the real route, DTO, current-authority check, projector and SQL.
        # Only the existing authenticated fixture identity and factory metadata
        # are supplied; no source guard, clock phase or Case method is patched.
        with TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda token: identities[token],
                schedule_service=service,
            ),
            raise_server_exceptions=True,
        ) as client:
            route = "withdrawals" if operation == "withdrawal" else "objections"
            return client.post(
                f"/v1/vacancies/{vacancy}/{route}/me",
                headers=_auth("staff-b"),
                json=command_body,
            )

    with ThreadPoolExecutor(max_workers=1) as pool:
        # Exiting this inner connection/transaction always releases the Case,
        # including on startup, observation or revoker timeout/assertion errors.
        # The pool is joined only after that release; worker SQL is also bounded.
        with app_conn_factory() as blocker, blocker.transaction():
            _require_app_connection(blocker)
            GucTenantScope(DB_TENANT_A).apply(blocker)
            locked = blocker.execute(
                "SELECT case_id::text FROM manager_cases "
                "WHERE tenant_id=%s AND store_id=%s AND case_id=%s FOR UPDATE",
                (DB_TENANT_A, DB_STORE_A, current.case_id),
            ).fetchone()
            assert locked == (current.case_id,)
            blocker_pid = blocker.info.backend_pid
            future = pool.submit(employee_post)
            _wait_for_case_block(admin, future, connected, worker, blocker_pid, namespace)
            assert worker["pid"] not in {blocker_pid, admin.info.backend_pid}
            if authority_change != "preserved":
                _change_authority(
                    admin_conn_factory,
                    authority_change,
                    transfer_store,
                    occupied_pids={blocker_pid, worker["pid"], admin.info.backend_pid},
                )
                # This observer sees the separate admin commit while the Case
                # barrier is still held; revocation is not rolled back/released
                # at the same time as the barrier.
                assert not _has_current_authority(admin)
            else:
                assert _has_current_authority(admin)
            _wait_for_case_block(admin, future, connected, worker, blocker_pid, namespace)
        result = future.result(timeout=10)

    after = _snapshot(admin, vacancy)
    if authority_change != "preserved":
        assert result.status_code == 403, (
            f"post-wait employee authority returned {result.status_code}"
        )
        assert result.json() == {"detail": "forbidden"}
        assert after == before, (
            "denial must roll back source/Case/events/links and operational effects"
        )
        assert _case_metadata(admin, current.case_id) == old_case
        return

    # A real Case-lock wait alone must not deny an employee whose current
    # authority remains intact, nor create operational execution authority.
    assert result.status_code == 201, f"current employee control returned {result.status_code}"
    receipt = result.json()
    assert receipt["artifact_kind"] == (
        "withdrawal" if operation == "withdrawal" else "employee_objection"
    )
    assert receipt["subject_staff_id"] == _STAFF_B
    assert receipt["effect_capability"] == "PROPOSAL_ONLY"
    assert receipt["external_effect_count"] == 0
    if operation == "withdrawal":
        assert receipt["payload"]["withdrawn_response_id"] == original_response["id"]
    else:
        assert receipt["payload"] == {
            "reason": command_body["reason"],
            "evidence_refs": command_body["evidence_refs"],
            "review_required": True,
        }
        assert receipt["risk_tier"] == "R2"
        assert receipt["approval_contract"] == "NONE"
    assert after["vacancy"] == before["vacancy"]
    assert len(after["artifacts"]) == len(before["artifacts"]) + 1
    assert set(before["artifacts"]).issubset(after["artifacts"])
    assert receipt["id"] in {artifact_id for artifact_id, _digest in after["artifacts"]}
    for table in _EFFECT_TABLES:
        assert after[table] == before[table], table
    actual_case = _case_metadata(admin, current.case_id)
    for field in ("run_refs", "approval_refs", "outbox_refs", "receipt_refs"):
        assert actual_case[field] == old_case[field], field
    if operation == "withdrawal" and lifecycle is CaseLifecycle.ASSESSING:
        assert actual_case == old_case
        assert receipt["payload"]["vacancy_reopened"] is True
        assert receipt["payload"]["review_required"] is False
        for table in _CASE_TABLES:
            assert after[table] == before[table], table
    else:
        assert actual_case["lifecycle"] == CaseLifecycle.NEEDS_TAKEOVER.value
        assert actual_case["version"] == current.version + 1
        if operation == "withdrawal":
            assert receipt["payload"]["vacancy_reopened"] is False
        assert receipt["payload"]["review_required"] is True
        assert len(after["manager_cases"]) == len(before["manager_cases"])
        assert len(after["manager_case_events"]) == len(before["manager_case_events"]) + 1
        for table in ("manager_case_events", "manager_case_links"):
            assert set(before[table]).issubset(after[table]), table
