"""U08 R2 authored PG boundaries for source changes during actual Case waits.

Author-only: not imported, collected or executed by the author. Three tests in
two legal Case states propose four source-conflict REDs and two independent
replay/fresh-command controls. These are statement-snapshot races, not a common
source-writer fence, Case-first/creation locking, liveness or full U08 acceptance.

All commands use the actual employee API/service/app role. Test-instance hooks
delegate the production projector and only observe/pause this test's transaction.
Stored bodies, private decisions, pg_stat_activity.query and SQL logs are not read.
Database-side digests are equality probes, never product hashes or authority.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.api.main import create_app
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_schedule_api_pg import _NOW, _STAFF_B, _auth
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_vacancy_admission_pg import _case_in_state, _ready_vacancy
from test.integration.test_schedule_vacancy_authority_wait_pg import (
    _EFFECT_TABLES,
    _require_app_connection,
    _snapshot,
    _wait_for_case_block,
)

pytestmark = pytest.mark.integration

_SELF = ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_A)
_LEGAL_STATES = (CaseLifecycle.ASSESSING, CaseLifecycle.PLANNED)
_CASE_TABLES = ("manager_cases", "manager_case_events", "manager_case_links")
_REASON = "synthetic R2 withdrawal"


@pytest.fixture(autouse=True)
def _actual_app_role_and_statement_snapshot(app_conn_factory):
    with app_conn_factory() as conn:
        _require_app_connection(conn)


def _source_case_snapshot(reader, vacancy, *, require_tenant_guc=False):
    """Compare own command rows visible to both the staff cursor and admin observer."""
    if require_tenant_guc:
        tenant = reader.execute(
            "SELECT current_setting('app.tenant_id',true) AS tenant_id"
        ).fetchone()["tenant_id"]
        assert tenant == DB_TENANT_A
    result = {}
    for table in _CASE_TABLES:
        result[table] = tuple(
            row["digest"]
            for row in reader.execute(
                f"SELECT md5(to_jsonb(snapshot_row)::text) AS digest "
                f"FROM {table} AS snapshot_row WHERE tenant_id=%s AND store_id=%s "
                "ORDER BY digest",
                (DB_TENANT_A, DB_STORE_A),
            ).fetchall()
        )
    result["vacancy"] = tuple(
        row["digest"]
        for row in reader.execute(
            "SELECT md5(to_jsonb(snapshot_row)::text) AS digest "
            "FROM schedule_vacancies AS snapshot_row "
            "WHERE tenant_id=%s AND store_id=%s AND id=%s",
            (DB_TENANT_A, DB_STORE_A, vacancy),
        ).fetchall()
    )
    result["artifacts"] = tuple(
        (str(row["id"]), row["digest"])
        for row in reader.execute(
            "SELECT id,md5(to_jsonb(snapshot_row)::text) AS digest "
            "FROM schedule_vacancy_artifacts AS snapshot_row "
            "WHERE tenant_id=%s AND store_id=%s AND vacancy_id=%s "
            "AND subject_staff_id=%s "
            "AND artifact_kind IN ('candidate_response','withdrawal','employee_objection') "
            "ORDER BY id",
            (DB_TENANT_A, DB_STORE_A, vacancy, _STAFF_B),
        ).fetchall()
    )
    return result


def _own_artifact_metadata(reader, vacancy, key):
    # Only exact fixture scope, source identity/hash/time and binding scalars.
    return reader.execute(
        "SELECT id,artifact_kind,payload_hash,created_at,"
        "payload->>'withdrawn_response_id' AS withdrawn_response_id,"
        "payload->>'response' AS response "
        "FROM schedule_vacancy_artifacts WHERE tenant_id=%s AND store_id=%s "
        "AND vacancy_id=%s AND subject_staff_id=%s AND idempotency_key=%s",
        (DB_TENANT_A, DB_STORE_A, vacancy, _STAFF_B, key),
    ).fetchone()


def _effects_snapshot(admin, vacancy):
    # Operational snapshots come from the initial admin observer, never the
    # first writer's staged app cursor.
    snapshot = _snapshot(admin, vacancy)
    result = {table: snapshot[table] for table in _EFFECT_TABLES}
    # Keep the privileged immutable-row audit independent of staff visibility.
    result["private_artifacts"] = tuple(
        (str(row["id"]), row["digest"])
        for row in admin.execute(
            "SELECT id,md5(to_jsonb(snapshot_row)::text) AS digest "
            "FROM schedule_vacancy_artifacts AS snapshot_row "
            "WHERE tenant_id=%s AND store_id=%s AND vacancy_id=%s "
            "AND (subject_staff_id IS DISTINCT FROM %s OR artifact_kind NOT IN "
            "('candidate_response','withdrawal','employee_objection')) ORDER BY id",
            (DB_TENANT_A, DB_STORE_A, vacancy, _STAFF_B),
        ).fetchall()
    )
    return result


def _observed_service(app_conn_factory, label):
    connected = Event()
    worker = {}
    namespace = f"u08-r2:{label}:{uuid4()}"

    def factory():
        conn = app_conn_factory()
        try:
            with conn.transaction():
                # Fixture factory metadata uses default tuple rows.
                _require_app_connection(conn)
                conn.execute(
                    "SELECT set_config('application_name',%s,false),"
                    "set_config('statement_timeout','12s',false),"
                    "set_config('lock_timeout','10s',false)",
                    (namespace,),
                )
            assert not worker, "one observed command uses one actual source transaction"
            worker["pid"] = conn.info.backend_pid
            connected.set()
            return conn
        except BaseException:
            conn.close()
            raise

    return PostgresScheduleService(factory, clock=lambda: _NOW), connected, worker, namespace


def _post(service, vacancy, operation, body):
    identities = {"staff-b": _SELF}
    with TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            schedule_service=service,
        ),
        raise_server_exceptions=True,
    ) as client:
        return client.post(
            f"/v1/vacancies/{vacancy}/{operation}/me",
            headers=_auth("staff-b"),
            json=body,
        )


def _withdraw_body(key):
    return {"reason": _REASON, "idempotency_key": key}


def _wait_for_staging(future, staged):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if future.done():
            future.result()  # propagate startup/factory/actual SQL/hook failure
            pytest.fail("first command completed before its staged Case barrier")
        if staged.wait(0.01):
            return
    pytest.fail("first actual command did not stage source and acquire its Case")


def _require_receipt(result, kind):
    assert result.status_code == 201, f"actual {kind} returned {result.status_code}"
    receipt = result.json()
    assert receipt["artifact_kind"] == kind
    assert receipt["subject_staff_id"] == _STAFF_B
    assert receipt["risk_tier"] == "R1" and receipt["approval_contract"] == "NONE"
    assert receipt["effect_capability"] == "PROPOSAL_ONLY"
    assert receipt["external_effect_count"] == 0
    assert receipt["payload_hash"] == canonical_payload_hash(receipt["payload"])
    return receipt


def _case_metadata(admin, case_id):
    return admin.execute(
        "SELECT lifecycle,version,run_refs,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND store_id=%s AND case_id=%s",
        (DB_TENANT_A, DB_STORE_A, case_id),
    ).fetchone()


def _assert_first_case_phase(admin, current, old_case, before, after):
    actual = _case_metadata(admin, current.case_id)
    for field in ("run_refs", "approval_refs", "outbox_refs", "receipt_refs"):
        assert actual[field] == old_case[field], field
    assert len(after["manager_cases"]) == len(before["manager_cases"])
    if current.lifecycle is CaseLifecycle.ASSESSING:
        assert actual == old_case
        for table in _CASE_TABLES:
            assert after[table] == before[table], table
    else:
        assert actual["lifecycle"] == CaseLifecycle.NEEDS_TAKEOVER.value
        assert actual["version"] == current.version + 1
        assert len(after["manager_case_events"]) == len(before["manager_case_events"]) + 1
        for table in ("manager_case_events", "manager_case_links"):
            assert set(before[table]).issubset(after[table]), table


@pytest.mark.parametrize("lifecycle", _LEGAL_STATES, ids=lambda state: state.value)
def test_different_withdrawal_keys_reject_the_second_writer_after_actual_case_wait(
    schedule_client, app_conn_factory, make_approval, lifecycle
):
    client, admin = schedule_client
    vacancy, response_a = _ready_vacancy(schedule_client)
    current = _case_in_state(admin, app_conn_factory, make_approval, vacancy, lifecycle)
    before = _source_case_snapshot(admin, vacancy)
    effects_before = _effects_snapshot(admin, vacancy)
    old_case = _case_metadata(admin, current.case_id)
    first_key, second_key = f"u08-r2:first:{uuid4()}", f"u08-r2:second:{uuid4()}"
    first_service, _first_connected, first_worker, _first_namespace = _observed_service(
        app_conn_factory, "first"
    )
    second_service, second_connected, second_worker, second_namespace = _observed_service(
        app_conn_factory, "second"
    )
    original = first_service._case_projector.transition_in_transaction
    staged = Event()
    release = Event()
    first_expected = {}

    def hold_after_actual_case(cur, projection, scope, **kwargs):
        case = original(cur, projection, scope, **kwargs)
        assert scope.tenant_id == DB_TENANT_A and case.case_id == current.case_id
        assert case.lifecycle is (
            CaseLifecycle.ASSESSING
            if lifecycle is CaseLifecycle.ASSESSING
            else CaseLifecycle.NEEDS_TAKEOVER
        )
        metadata = _own_artifact_metadata(cur, vacancy, first_key)
        assert metadata is not None and metadata["withdrawn_response_id"] == response_a["id"]
        first_expected["metadata"] = metadata
        first_expected["snapshot"] = _source_case_snapshot(cur, vacancy, require_tenant_guc=True)
        assert len(first_expected["snapshot"]["artifacts"]) == len(before["artifacts"]) + 1
        assert set(before["artifacts"]).issubset(first_expected["snapshot"]["artifacts"])
        # The production projector has returned with the Case lock held; the
        # source and Case are still in its caller's uncommitted transaction.
        staged.set()
        assert release.wait(8), "first actual Case/source staging barrier was not released"
        return case

    first_service._case_projector.transition_in_transaction = hold_after_actual_case
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            first = pool.submit(
                _post, first_service, vacancy, "withdrawals", _withdraw_body(first_key)
            )
            _wait_for_staging(first, staged)
            second = pool.submit(
                _post, second_service, vacancy, "withdrawals", _withdraw_body(second_key)
            )
            _wait_for_case_block(
                admin,
                second,
                second_connected,
                second_worker,
                first_worker["pid"],
                second_namespace,
            )
            assert second_worker["pid"] not in {first_worker["pid"], admin.info.backend_pid}
            release.set()
            first_result = first.result(timeout=10)
            second_result = second.result(timeout=10)
        finally:
            # Always free the first source Tx before joining either future.
            release.set()

    first_receipt = _require_receipt(first_result, "withdrawal")
    assert first_receipt["payload"]["withdrawn_response_id"] == response_a["id"]
    assert first_receipt["id"] == str(first_expected["metadata"]["id"])
    assert first_receipt["payload_hash"] == first_expected["metadata"]["payload_hash"]
    assert second_result.status_code == 409, (
        f"second different-key withdrawal returned {second_result.status_code}"
    )
    assert second_result.json() == {"detail": "schedule_version_conflict"}
    # Expected digests were frozen BEFORE second launch inside the first cur.
    # A post-first-commit observer baseline could accidentally include bad W2.
    after = _source_case_snapshot(admin, vacancy)
    assert after == first_expected["snapshot"]
    assert _own_artifact_metadata(admin, vacancy, second_key) is None
    assert _effects_snapshot(admin, vacancy) == effects_before
    _assert_first_case_phase(admin, current, old_case, before, after)
    replay = client.post(
        f"/v1/vacancies/{vacancy}/withdrawals/me",
        headers=_auth("staff-b"),
        json=_withdraw_body(first_key),
    )
    _require_receipt(replay, "withdrawal")
    assert replay.content == first_result.content
    assert _source_case_snapshot(admin, vacancy) == after
    assert _effects_snapshot(admin, vacancy) == effects_before


@pytest.mark.parametrize("lifecycle", _LEGAL_STATES, ids=lambda state: state.value)
def test_current_source_prefix_serializes_a_new_reply_after_a_case_waiting_withdrawal(
    schedule_client, app_conn_factory, make_approval, lifecycle
):
    client, admin = schedule_client
    vacancy, response_a = _ready_vacancy(schedule_client)
    current = _case_in_state(admin, app_conn_factory, make_approval, vacancy, lifecycle)
    before = _source_case_snapshot(admin, vacancy)
    effects_before = _effects_snapshot(admin, vacancy)
    old_key, response_c_key = f"u08-r2:old:{uuid4()}", f"u08-r2:C:{uuid4()}"
    old_service, connected, worker, namespace = _observed_service(app_conn_factory, "old")
    c_service, c_connected, c_worker, c_namespace = _observed_service(
        app_conn_factory, "replacement"
    )
    original = old_service._case_projector.transition_in_transaction
    staged = {}

    def observe_staged_binding_then_actual_case_wait(cur, projection, scope, **kwargs):
        assert scope.tenant_id == DB_TENANT_A
        staged["metadata"] = _own_artifact_metadata(cur, vacancy, old_key)
        assert staged["metadata"]["withdrawn_response_id"] == response_a["id"]
        return original(cur, projection, scope, **kwargs)

    old_service._case_projector.transition_in_transaction = (
        observe_staged_binding_then_actual_case_wait
    )
    cycle_entered = Event()
    actual_cycle_lock = c_service._lock_vacancy_cycle

    def observe_cycle_prefix(cur, actor, request):
        cycle_entered.set()
        return actual_cycle_lock(cur, actor, request)

    c_service._lock_vacancy_cycle = observe_cycle_prefix
    with ThreadPoolExecutor(max_workers=2) as pool:
        with app_conn_factory() as blocker, blocker.transaction():
            _require_app_connection(blocker)
            GucTenantScope(DB_TENANT_A).apply(blocker)
            assert blocker.execute(
                "SELECT case_id::text FROM manager_cases "
                "WHERE tenant_id=%s AND store_id=%s AND case_id=%s FOR UPDATE",
                (DB_TENANT_A, DB_STORE_A, current.case_id),
            ).fetchone() == (current.case_id,)
            blocker_pid = blocker.info.backend_pid
            old = pool.submit(_post, old_service, vacancy, "withdrawals", _withdraw_body(old_key))
            _wait_for_case_block(admin, old, connected, worker, blocker_pid, namespace)
            replacement = pool.submit(
                _post,
                c_service,
                vacancy,
                "responses",
                {"response": "available", "idempotency_key": response_c_key},
            )
            assert cycle_entered.wait(5)
            # The same pg_blocking_pids observer now verifies the source prefix:
            # the new reply waits for the old writer, not for the Case holder.
            _wait_for_case_block(
                admin, replacement, c_connected, c_worker, worker["pid"], c_namespace
            )
            assert not replacement.done() and not old.done()
            assert c_worker["pid"] not in {worker["pid"], blocker_pid, admin.info.backend_pid}
            assert _source_case_snapshot(admin, vacancy) == before
            assert _own_artifact_metadata(admin, vacancy, response_c_key) is None
            assert _own_artifact_metadata(admin, vacancy, old_key) is None
            assert _effects_snapshot(admin, vacancy) == effects_before
        withdrawal = _require_receipt(old.result(timeout=10), "withdrawal")
        response_c = _require_receipt(replacement.result(timeout=10), "candidate_response")
    assert withdrawal["payload"]["withdrawn_response_id"] == response_a["id"]
    assert response_c["payload"]["constraint_revalidation"]["status"] == "passed"
    after = _source_case_snapshot(admin, vacancy)
    assert len(after["artifacts"]) == len(before["artifacts"]) + 2
    assert _effects_snapshot(admin, vacancy) == effects_before
    status = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b"))
    assert status.status_code == 200
    assert status.json()["data"]["response_state"] == "available"
    assert (
        status.json()["data"]["latest_response_ref"]
        == f"state:schedule_vacancy_artifacts:{response_c['id']}"
    )
    fresh = client.post(
        f"/v1/vacancies/{vacancy}/withdrawals/me",
        headers=_auth("staff-b"),
        json=_withdraw_body(f"u08-r2:fresh:{uuid4()}"),
    )
    fresh_receipt = _require_receipt(fresh, "withdrawal")
    assert fresh_receipt["payload"]["withdrawn_response_id"] == response_c["id"]
    assert (
        client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b")).json()["data"][
            "response_state"
        ]
        == "withdrawn"
    )
    assert _effects_snapshot(admin, vacancy) == effects_before


@pytest.mark.parametrize("lifecycle", _LEGAL_STATES, ids=lambda state: state.value)
def test_historical_exact_receipt_and_fresh_latest_response_are_independent_positive_controls(
    schedule_client, app_conn_factory, make_approval, lifecycle
):
    client, admin = schedule_client
    vacancy, response_a = _ready_vacancy(schedule_client)
    current = _case_in_state(admin, app_conn_factory, make_approval, vacancy, lifecycle)
    before = _source_case_snapshot(admin, vacancy)
    effects_before = _effects_snapshot(admin, vacancy)
    old_case = _case_metadata(admin, current.case_id)
    first_key, c_key = f"u08-r2:control:first:{uuid4()}", f"u08-r2:control:C:{uuid4()}"
    first = client.post(
        f"/v1/vacancies/{vacancy}/withdrawals/me",
        headers=_auth("staff-b"),
        json=_withdraw_body(first_key),
    )
    first_receipt = _require_receipt(first, "withdrawal")
    assert first_receipt["payload"]["withdrawn_response_id"] == response_a["id"]
    after_first = _source_case_snapshot(admin, vacancy)
    assert len(after_first["artifacts"]) == len(before["artifacts"]) + 1
    assert set(before["artifacts"]).issubset(after_first["artifacts"])
    _assert_first_case_phase(admin, current, old_case, before, after_first)
    assert _effects_snapshot(admin, vacancy) == effects_before

    c = client.post(
        f"/v1/vacancies/{vacancy}/responses/me",
        headers=_auth("staff-b"),
        json={"response": "available", "idempotency_key": c_key},
    )
    response_c = _require_receipt(c, "candidate_response")
    assert response_c["payload"]["constraint_revalidation"]["status"] == "passed"
    after_c = _source_case_snapshot(admin, vacancy)
    assert len(after_c["artifacts"]) == len(after_first["artifacts"]) + 1
    assert set(after_first["artifacts"]).issubset(after_c["artifacts"])
    for table in (*_CASE_TABLES, "vacancy"):
        assert after_c[table] == after_first[table], table
    status = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b"))
    assert status.status_code == 200
    assert status.json()["data"]["response_state"] == "available"
    assert status.json()["data"]["latest_response_ref"] == (
        f"state:schedule_vacancy_artifacts:{response_c['id']}"
    )
    replay = client.post(
        f"/v1/vacancies/{vacancy}/withdrawals/me",
        headers=_auth("staff-b"),
        json=_withdraw_body(first_key),
    )
    replay_receipt = _require_receipt(replay, "withdrawal")
    assert replay.content == first.content
    assert replay_receipt["payload"]["withdrawn_response_id"] == response_a["id"]
    assert _source_case_snapshot(admin, vacancy) == after_c
    assert _effects_snapshot(admin, vacancy) == effects_before

    fresh = client.post(
        f"/v1/vacancies/{vacancy}/withdrawals/me",
        headers=_auth("staff-b"),
        json=_withdraw_body(f"u08-r2:control:fresh:{uuid4()}"),
    )
    fresh_receipt = _require_receipt(fresh, "withdrawal")
    assert fresh_receipt["id"] != first_receipt["id"]
    assert fresh_receipt["payload"]["withdrawn_response_id"] == response_c["id"]
    after_fresh = _source_case_snapshot(admin, vacancy)
    assert len(after_fresh["artifacts"]) == len(after_c["artifacts"]) + 1
    assert set(after_c["artifacts"]).issubset(after_fresh["artifacts"])
    for table in (*_CASE_TABLES, "vacancy"):
        assert after_fresh[table] == after_c[table], table
    assert _effects_snapshot(admin, vacancy) == effects_before
