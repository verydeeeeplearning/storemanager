"""U08 Phase A admission on actual app-role SQL and the unchanged legal Case graph.

Authored for the parent's sole PG session; not collected or executed by the author.
Sequential phase/replay coverage does not prove Phase B authority races, first-creation
locking, queued Store/Case writer liveness, dispatch cancellation, or full U08 completion.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import (
    CompletionContract,
    CompletionEvidence,
    transition_manager_case,
)
from src.domain.services.manager_case_projection import project_feature_case
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.api.schedules import PostgresScheduleService, _vacancy_case_projection
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_schedule_api_pg import (
    _MANAGER,
    _STAFF_B,
    _auth,
    _own_reply_vacancy,
)
from test.integration.test_schedule_api_pg import schedule_client as schedule_client

pytestmark = pytest.mark.integration

_SELF = ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_A)
_TERMINAL = (CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED)
_OPERATIONS = ("withdrawals", "objections")
_PATHS = {
    CaseLifecycle.DETECTED: (),
    CaseLifecycle.ASSESSING: (CaseLifecycle.ASSESSING,),
    CaseLifecycle.PLANNED: (CaseLifecycle.ASSESSING, CaseLifecycle.PLANNED),
    CaseLifecycle.AWAITING_APPROVAL: (
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.AWAITING_APPROVAL,
    ),
    CaseLifecycle.EXECUTING: (
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.EXECUTING,
    ),
    CaseLifecycle.MONITORING: (
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.EXECUTING,
        CaseLifecycle.MONITORING,
    ),
    CaseLifecycle.FAILED: (CaseLifecycle.ASSESSING, CaseLifecycle.FAILED),
    CaseLifecycle.NEEDS_TAKEOVER: (CaseLifecycle.ASSESSING, CaseLifecycle.NEEDS_TAKEOVER),
    CaseLifecycle.RESOLVED: (
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.EXECUTING,
        CaseLifecycle.RESOLVED,
    ),
    CaseLifecycle.CANCELLED: (CaseLifecycle.CANCELLED,),
}


@pytest.fixture(autouse=True)
def _require_actual_app_role(app_conn_factory):
    with app_conn_factory() as conn:
        role, superuser, bypass = conn.execute(
            "SELECT current_user,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
    assert role == "app" and not superuser and not bypass


def _ready_vacancy(schedule_client, *, response="available"):
    client, _admin = schedule_client
    vacancy, _cycle = _own_reply_vacancy(schedule_client)
    receipt = None
    if response is not None:
        reply = client.post(
            f"/v1/vacancies/{vacancy}/responses/me",
            headers=_auth("staff-b"),
            json={"response": response, "idempotency_key": "u08-admission:original-response"},
        )
        assert reply.status_code == 201, reply.text
        receipt = reply.json()
    return vacancy, receipt


def _projection(admin, vacancy):
    row = admin.execute(
        "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND store_id=%s AND id=%s",
        (DB_TENANT_A, DB_STORE_A, vacancy),
    ).fetchone()
    assert row is not None
    return _vacancy_case_projection(_SELF, row)


def _advance_case(app_conn_factory, current, targets, *, approval_ref=None):
    repository = PostgresManagerCaseRepository(app_conn_factory)
    scope = GucTenantScope(DB_TENANT_A)
    for target in targets:
        with app_conn_factory() as conn:
            now = conn.execute("SELECT clock_timestamp()").fetchone()[0]
        change = transition_manager_case(
            case=current,
            expected_tenant_id=DB_TENANT_A,
            expected_store_id=DB_STORE_A,
            target=target,
            event_id=str(uuid4()),
            idempotency_key=f"u08-admission:legal-step:{uuid4()}",
            actor_type="product_user",
            actor_ref=_MANAGER,
            occurred_at=max(now, current.updated_at),
            approval_ref=approval_ref if target is CaseLifecycle.AWAITING_APPROVAL else None,
            completion_contract=CompletionContract(human_attestation_required=True)
            if target is CaseLifecycle.RESOLVED
            else None,
            completion_evidence=CompletionEvidence(
                human_attestation_ref="attestation:synthetic-u08-local-completion"
            )
            if target is CaseLifecycle.RESOLVED
            else None,
        )
        current = repository.compare_and_set(change, current.version, scope, store_id=DB_STORE_A)
    return current


def _case_in_state(admin, app_conn_factory, make_approval, vacancy, lifecycle):
    if lifecycle is None:
        assert admin.execute("SELECT count(*) n FROM manager_cases").fetchone()["n"] == 0
        return None
    opened = project_feature_case(
        _projection(admin, vacancy), actor_type="product_user", actor_ref=_STAFF_B
    )
    current = PostgresManagerCaseRepository(app_conn_factory).create(
        opened, GucTenantScope(DB_TENANT_A), store_id=DB_STORE_A
    )
    approval_ref = None
    if lifecycle is CaseLifecycle.AWAITING_APPROVAL:
        # An existing pending fixture is a reference, never fabricated approved authority.
        approval_id = make_approval(DB_TENANT_A, idem=f"u08-admission:pending:{vacancy}")
        assert (
            admin.execute(
                "SELECT status FROM approval_requests WHERE id=%s", (approval_id,)
            ).fetchone()["status"]
            == "pending"
        )
        approval_ref = f"approval:{approval_id}"
    current = _advance_case(app_conn_factory, current, _PATHS[lifecycle], approval_ref=approval_ref)
    assert current.lifecycle is lifecycle
    return current


def _finish_existing_case(admin, app_conn_factory, vacancy, terminal):
    case_id = project_feature_case(
        _projection(admin, vacancy), actor_type="product_user", actor_ref=_STAFF_B
    ).case.case_id
    current = PostgresManagerCaseRepository(app_conn_factory).load(
        case_id, GucTenantScope(DB_TENANT_A), store_id=DB_STORE_A
    )
    assert current.lifecycle in {CaseLifecycle.ASSESSING, CaseLifecycle.NEEDS_TAKEOVER}
    if terminal is CaseLifecycle.CANCELLED:
        path = (terminal,)
    else:
        prefix = (
            (CaseLifecycle.ASSESSING,) if current.lifecycle is CaseLifecycle.NEEDS_TAKEOVER else ()
        )
        path = prefix + (CaseLifecycle.PLANNED, CaseLifecycle.EXECUTING, terminal)
    final = _advance_case(app_conn_factory, current, path)
    assert final.lifecycle is terminal


def _snapshot(admin, vacancy):
    snapshot = {}
    for table, order in (
        ("manager_cases", "case_id"),
        ("manager_case_events", "event_id"),
        ("manager_case_links", "case_id,ref_kind,ref_id"),
        ("approval_requests", "id"),
        ("graph_runs", "run_id"),
        ("graph_resumes", "id"),
        ("outbox", "id"),
        ("shifts", "id"),
    ):
        snapshot[table] = admin.execute(
            f"SELECT * FROM {table} WHERE tenant_id=%s ORDER BY {order}", (DB_TENANT_A,)
        ).fetchall()
    snapshot["artifacts"] = admin.execute(
        "SELECT * FROM schedule_vacancy_artifacts WHERE tenant_id=%s AND vacancy_id=%s "
        "ORDER BY created_at,id",
        (DB_TENANT_A, vacancy),
    ).fetchall()
    return snapshot


def _command(vacancy, operation, *, key="u08-admission:self-command", reason=None):
    body = {
        "idempotency_key": key,
        "reason": reason or ("synthetic withdrawal" if operation == "withdrawals" else "review"),
    }
    if operation == "objections":
        body["evidence_refs"] = [f"schedule-vacancy:{vacancy}"]
    return body


def _post(client, vacancy, operation, body):
    return client.post(
        f"/v1/vacancies/{vacancy}/{operation}/me", headers=_auth("staff-b"), json=body
    )


def _assert_no_operational_writes(before, after):
    for table in ("approval_requests", "graph_runs", "graph_resumes", "outbox", "shifts"):
        assert after[table] == before[table], table


@pytest.mark.parametrize("lifecycle", [None, *CaseLifecycle])
@pytest.mark.parametrize("operation", _OPERATIONS)
def test_current_phase_actions_and_actual_new_receipt_use_the_same_legal_target(
    schedule_client, app_conn_factory, make_approval, lifecycle, operation
):
    client, admin = schedule_client
    vacancy, response = _ready_vacancy(schedule_client)
    current = _case_in_state(admin, app_conn_factory, make_approval, vacancy, lifecycle)
    before = _snapshot(admin, vacancy)
    status = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b"))
    assert status.status_code == 200, status.text
    assert _snapshot(admin, vacancy) == before, "GET must not create or mutate a Case"
    action = "withdraw_response" if operation == "withdrawals" else "submit_objection"
    advertised = action in status.json()["available_actions"]
    result = _post(client, vacancy, operation, _command(vacancy, operation))
    if lifecycle in _TERMINAL:
        assert not advertised
        assert result.status_code == 409, result.text
        assert result.json() == {"detail": "schedule_version_conflict"}
        assert _snapshot(admin, vacancy) == before
        return

    assert advertised and result.status_code == 201, result.text
    receipt = result.json()
    assert receipt["effect_capability"] == "PROPOSAL_ONLY"
    assert receipt["external_effect_count"] == 0
    assert receipt["payload_hash"] == canonical_payload_hash(receipt["payload"])
    assert receipt["subject_staff_id"] == _STAFF_B
    target = (
        CaseLifecycle.ASSESSING
        if operation == "withdrawals"
        and lifecycle in {None, CaseLifecycle.DETECTED, CaseLifecycle.ASSESSING}
        else CaseLifecycle.NEEDS_TAKEOVER
    )
    after = _snapshot(admin, vacancy)
    assert len(after["artifacts"]) == len(before["artifacts"]) + 1
    assert after["artifacts"][:-1] == before["artifacts"]
    stored = after["artifacts"][-1]
    assert str(stored["id"]) == receipt["id"]
    assert str(stored["tenant_id"]) == DB_TENANT_A
    assert str(stored["store_id"]) == DB_STORE_A
    assert stored["actor_id"] == stored["subject_staff_id"] == _STAFF_B
    assert stored["actor_role"] == "staff"
    assert stored["payload"] == receipt["payload"]
    assert stored["payload_hash"] == receipt["payload_hash"]
    [actual_case] = after["manager_cases"]
    assert actual_case["lifecycle"] == target.value
    if lifecycle is None:
        steps = 2 if operation == "withdrawals" else 3  # includes the new open event
        assert actual_case["version"] == steps
    elif lifecycle is target:
        steps = 0
        for table in ("manager_cases", "manager_case_events", "manager_case_links"):
            assert after[table] == before[table], "same-phase source is not a new Case event"
    else:
        steps = 2 if lifecycle is CaseLifecycle.DETECTED and operation == "objections" else 1
        assert actual_case["version"] == current.version + steps
    assert len(after["manager_case_events"]) == len(before["manager_case_events"]) + steps
    if current is not None:
        for field in ("run_refs", "approval_refs", "outbox_refs", "receipt_refs"):
            assert actual_case[field] == before["manager_cases"][0][field]
    if operation == "withdrawals":
        assert receipt["payload"]["withdrawn_response_id"] == response["id"]
        assert receipt["payload"]["vacancy_reopened"] is (target is CaseLifecycle.ASSESSING)
        assert receipt["payload"]["review_required"] is (target is CaseLifecycle.NEEDS_TAKEOVER)
        assert receipt["payload"]["fairness_penalty_applied"] is False
    else:
        assert receipt["payload"]["review_required"] is True
    _assert_no_operational_writes(before, after)


@pytest.mark.parametrize("terminal", _TERMINAL)
@pytest.mark.parametrize("response", [None, "unavailable", "question"])
def test_terminal_new_withdrawal_conflict_precedes_nonterminal_response_preconditions(
    schedule_client, app_conn_factory, make_approval, terminal, response
):
    client, admin = schedule_client
    vacancy, _receipt = _ready_vacancy(schedule_client, response=response)
    _case_in_state(admin, app_conn_factory, make_approval, vacancy, terminal)
    before = _snapshot(admin, vacancy)
    result = _post(client, vacancy, "withdrawals", _command(vacancy, "withdrawals"))
    assert result.status_code == 409, result.text
    assert result.json() == {"detail": "schedule_version_conflict"}
    assert _snapshot(admin, vacancy) == before


@pytest.mark.parametrize("terminal", _TERMINAL)
@pytest.mark.parametrize("operation", _OPERATIONS)
def test_exact_historical_receipt_in_terminal_case_does_not_repeat_or_reopen_anything(
    schedule_client, app_conn_factory, terminal, operation
):
    client, admin = schedule_client
    vacancy, _response = _ready_vacancy(schedule_client)
    body = _command(vacancy, operation)
    first = _post(client, vacancy, operation, body)
    assert first.status_code == 201, first.text
    _finish_existing_case(admin, app_conn_factory, vacancy, terminal)
    before = _snapshot(admin, vacancy)
    replay = _post(client, vacancy, operation, body)
    assert replay.status_code == 201, replay.text
    assert replay.json() == first.json()
    assert _snapshot(admin, vacancy) == before


@pytest.mark.security
@pytest.mark.parametrize("invalid", ["revoked", "changed_command"])
@pytest.mark.parametrize("terminal", _TERMINAL)
@pytest.mark.parametrize("operation", _OPERATIONS)
def test_terminal_replay_still_checks_current_employee_and_immutable_command(
    schedule_client, app_conn_factory, terminal, operation, invalid
):
    client, admin = schedule_client
    vacancy, _response = _ready_vacancy(schedule_client)
    body = _command(vacancy, operation)
    first = _post(client, vacancy, operation, body)
    assert first.status_code == 201, first.text
    _finish_existing_case(admin, app_conn_factory, vacancy, terminal)
    if invalid == "revoked":
        admin.execute(
            "UPDATE tenant_memberships SET status='revoked' "
            "WHERE tenant_id=%s AND store_id=%s AND user_id=%s AND role='staff'",
            (DB_TENANT_A, DB_STORE_A, _STAFF_B),
        )
        expected = 403
    else:
        body = {**body, "reason": "changed human intent"}
        expected = 422
    before = _snapshot(admin, vacancy)
    replay = _post(client, vacancy, operation, body)
    assert replay.status_code == expected, replay.text
    assert _snapshot(admin, vacancy) == before


@pytest.mark.parametrize("lifecycle", [None, CaseLifecycle.PLANNED])
@pytest.mark.parametrize("operation", _OPERATIONS)
def test_legacy_receipt_keeps_original_derived_payload_hash_and_missing_case(
    schedule_client, app_conn_factory, make_approval, lifecycle, operation
):
    client, admin = schedule_client
    vacancy, response = _ready_vacancy(schedule_client)
    body = _command(vacancy, operation, key="u08-admission:legacy-receipt")
    if operation == "withdrawals":
        payload = {
            "reason": body["reason"],
            "withdrawn_response_id": response["id"],
            "vacancy_reopened": True,
            "fairness_penalty_applied": False,
        }
        kind, risk = "withdrawal", "R1"
    else:
        payload = {
            "reason": body["reason"],
            "evidence_refs": body["evidence_refs"],
            "review_required": True,
        }
        kind, risk = "employee_objection", "R2"
    # Model immutable historical receipt through the existing app writer. No row rewrite,
    # trigger bypass, or present-day claim that this old receipt already created a Case.
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            PostgresScheduleService._self_access(cur, _SELF, DB_STORE_A)
            original = PostgresScheduleService._insert_artifact(
                cur,
                _SELF,
                store_id=DB_STORE_A,
                vacancy_id=vacancy,
                artifact_kind=kind,
                subject_staff_id=_STAFF_B,
                payload=payload,
                risk_tier=risk,
                approval_contract="NONE",
                idempotency_key=body["idempotency_key"],
            )
    _case_in_state(admin, app_conn_factory, make_approval, vacancy, lifecycle)
    before = _snapshot(admin, vacancy)
    replay = _post(client, vacancy, operation, body)
    assert replay.status_code == 201, replay.text
    receipt = replay.json()
    assert receipt["id"] == str(original["id"])
    assert receipt["payload"] == payload
    assert receipt["payload_hash"] == original["payload_hash"] == canonical_payload_hash(payload)
    assert receipt["effect_capability"] == "PROPOSAL_ONLY"
    assert receipt["external_effect_count"] == 0
    assert _snapshot(admin, vacancy) == before


def test_withdrawn_self_status_preserves_exact_replay_and_rejects_a_new_withdrawal_key(
    schedule_client, app_conn_factory, make_approval
):
    client, admin = schedule_client
    vacancy, response = _ready_vacancy(schedule_client)
    _case_in_state(admin, app_conn_factory, make_approval, vacancy, CaseLifecycle.ASSESSING)
    body_a = _command(vacancy, "withdrawals", key="u08-admission:source-state:A")
    first = _post(client, vacancy, "withdrawals", body_a)
    assert first.status_code == 201, first.text
    receipt = first.json()
    assert receipt["payload"]["withdrawn_response_id"] == response["id"]
    assert receipt["payload_hash"] == canonical_payload_hash(receipt["payload"])
    before = _snapshot(admin, vacancy)
    status = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b"))
    assert status.status_code == 200, status.text
    assert status.json()["data"]["response_state"] == "withdrawn"
    assert "withdraw_response" not in status.json()["available_actions"]
    assert _snapshot(admin, vacancy) == before
    replay = _post(client, vacancy, "withdrawals", body_a)
    assert replay.status_code == 201 and replay.json() == receipt
    assert _snapshot(admin, vacancy) == before

    duplicate = _post(
        client,
        vacancy,
        "withdrawals",
        _command(vacancy, "withdrawals", key="u08-admission:source-state:B"),
    )
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json() == {"detail": "schedule_version_conflict"}
    assert _snapshot(admin, vacancy) == before


def test_new_available_response_can_be_withdrawn_without_mutating_the_old_receipt_or_case(
    schedule_client, app_conn_factory, make_approval
):
    client, admin = schedule_client
    vacancy, _response = _ready_vacancy(schedule_client)
    _case_in_state(admin, app_conn_factory, make_approval, vacancy, CaseLifecycle.ASSESSING)
    body_a = _command(vacancy, "withdrawals", key="u08-admission:source-state:A")
    first = _post(client, vacancy, "withdrawals", body_a)
    assert first.status_code == 201, first.text
    original_receipt = first.json()
    after_first = _snapshot(admin, vacancy)
    status = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b"))
    assert status.status_code == 200, status.text
    assert status.json()["data"]["response_state"] == "withdrawn"
    assert "withdraw_response" not in status.json()["available_actions"]
    assert "submit_response" in status.json()["available_actions"]

    replacement = client.post(
        f"/v1/vacancies/{vacancy}/responses/me",
        headers=_auth("staff-b"),
        json={"response": "available", "idempotency_key": "u08-admission:source-state:C"},
    )
    assert replacement.status_code == 201, replacement.text
    status = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b"))
    assert status.status_code == 200, status.text
    assert status.json()["data"]["response_state"] == "available"
    assert "withdraw_response" in status.json()["available_actions"]
    second = _post(
        client,
        vacancy,
        "withdrawals",
        _command(vacancy, "withdrawals", key="u08-admission:source-state:D"),
    )
    assert second.status_code == 201, second.text
    receipt = second.json()
    assert receipt["id"] != original_receipt["id"]
    assert receipt["payload"]["withdrawn_response_id"] == replacement.json()["id"]
    assert receipt["payload_hash"] == canonical_payload_hash(receipt["payload"])
    assert receipt["external_effect_count"] == 0
    after_second = _snapshot(admin, vacancy)
    by_id = {str(row["id"]): row for row in after_second["artifacts"]}
    for original in after_first["artifacts"]:
        assert by_id[str(original["id"])] == original
    assert len(after_second["artifacts"]) == len(after_first["artifacts"]) + 2
    for table in ("manager_cases", "manager_case_events", "manager_case_links"):
        assert after_second[table] == after_first[table]
    _assert_no_operational_writes(after_first, after_second)
    replay = _post(client, vacancy, "withdrawals", body_a)
    assert replay.status_code == 201 and replay.json() == original_receipt
    assert _snapshot(admin, vacancy) == after_second
    status = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b"))
    assert status.status_code == 200, status.text
    assert status.json()["data"]["response_state"] == "withdrawn"
    assert "withdraw_response" not in status.json()["available_actions"]
