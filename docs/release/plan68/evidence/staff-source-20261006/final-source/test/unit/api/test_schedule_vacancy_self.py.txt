"""U08 self-command boundaries without a PostgreSQL connection.

The service and authority/replay rules run unchanged; the cursor supplies existing
authority rows. SQL isolation, locking and concurrent transactions require PG tests.
"""

from contextlib import contextmanager, nullcontext
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import (
    CompletionContract,
    CompletionEvidence,
    transition_manager_case,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_case_projection import project_feature_case
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.api.schedules import (
    PostgresScheduleService,
    ScheduleVersionConflict,
    VacancyObjectionBody,
    VacancyResponseBody,
    VacancyWithdrawalBody,
    _vacancy_case_projection,
    create_schedule_router,
)
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector

_TENANT, _STORE, _ACTOR = str(uuid4()), str(uuid4()), "candidate-self"
_NOW = datetime(2026, 10, 5, 0, tzinfo=UTC)
_IDENTITY = ProductIdentity(_TENANT, _ACTOR, "staff", _STORE)


class AuthorityRows:
    def __init__(self, *, related=True, affected=False, eligible=True):
        self.active = True
        self.vacancy = {
            "id": str(uuid4()),
            "tenant_id": _TENANT,
            "store_id": _STORE,
            "staff_id": _ACTOR if affected else "affected-other",
            "affected_shift_id": str(uuid4()),
            "attendance_record_id": str(uuid4()),
            "absence_evidence_ref": "attendance:confirmed",
            "shift_start_at": _NOW + timedelta(hours=1),
            "shift_end_at": _NOW + timedelta(hours=5),
            "detected_at": _NOW,
            "payload_hash": "a" * 64,
        }
        self.snapshot = {
            "id": str(uuid4()),
            "payload": {
                "candidates": [{"staff_id": _ACTOR, "eligible": eligible}] if related else []
            },
            "payload_hash": "b" * 64,
            "created_at": _NOW,
        }
        self.eligible = eligible
        self.watermark = "c" * 64
        self.artifacts = []
        self.source_receipts = []
        self.in_transaction = False
        self.transactions = []
        self.last_cursor = None
        self.case = None
        self.case_events = []
        self.case_reads = []

    def connect(self):
        return nullcontext(self)

    @contextmanager
    def transaction(self):
        before = deepcopy((self.artifacts, self.source_receipts, self.case, self.case_events))
        self.in_transaction = True
        try:
            yield
        except BaseException:
            self.artifacts, self.source_receipts, self.case, self.case_events = before
            self.transactions.append("rollback")
            raise
        else:
            self.transactions.append("commit")
        finally:
            self.in_transaction = False

    def cursor(self, **_kwargs):
        self.last_cursor = Cursor(self)
        return nullcontext(self.last_cursor)

    def execute(self, sql, params=()):
        assert "set_config" in sql


class Cursor:
    def __init__(self, rows):
        self.rows = rows
        self.result = []

    def execute(self, sql, params=()):
        rows = self.rows
        if "pg_advisory_xact_lock" in sql:
            self.result = []
        elif "FROM schedule_cycles" in sql:
            # This DB-free fixture has no cycle; actual cycle locking is covered
            # by the app-role concurrent PostgreSQL source/authority tests.
            assert "tenant_id=%s AND store_id=%s" in sql and sql.endswith("FOR UPDATE")
            self.result = []
        elif "FROM manager_vacancy_contact_receipts" in sql:
            # This existing response fixture has no published inquiry. Real APP
            # contents/current own RLS are proved in the PostgreSQL owner tests.
            self.result = []
        elif "FROM schedule_vacancies" in sql:
            self.result = [rows.vacancy]
        elif "FROM tenant_memberships" in sql:
            self.result = [{"active": True}] if rows.active else []
        elif "FROM manager_cases" in sql:
            rows.case_reads.append((sql, params))
            self.result = [{"lifecycle": rows.case.lifecycle.value}] if rows.case else []
        elif "app.schedule_vacancy_own_candidate" in sql:
            listed = rows.snapshot["payload"].get("candidates", []) if rows.snapshot else []
            mine = next((item for item in listed if item.get("staff_id") == _ACTOR), None)
            self.result = (
                [{"snapshot_id": rows.snapshot["id"], "candidate_eligible": mine["eligible"]}]
                if mine is not None
                else []
            )
        elif "app.schedule_vacancy_own_reviews" in sql:
            self.result = [
                {
                    **row,
                    "payload": {key: row["payload"][key] for key in ("objection_id", "outcome")},
                }
                for row in rows.artifacts
                if row["artifact_kind"] == "fairness_review"
            ]
        elif "AND idempotency_key=%s" in sql:
            self.result = [
                row
                for row in rows.artifacts
                if row["tenant_id"] == params[0] and row["idempotency_key"] == params[1]
            ]
        elif "INSERT INTO schedule_vacancy_artifacts" in sql:
            row = dict(
                zip(
                    (
                        "id",
                        "tenant_id",
                        "store_id",
                        "vacancy_id",
                        "artifact_kind",
                        "subject_staff_id",
                        "actor_id",
                        "actor_role",
                        "payload",
                        "payload_hash",
                        "risk_tier",
                        "approval_contract",
                        "idempotency_key",
                    ),
                    params,
                    strict=True,
                )
            )
            row["payload"] = row["payload"].obj
            row.update(created_at=_NOW, effect_capability="PROPOSAL_ONLY", external_effect_count=0)
            rows.artifacts.append(row)
            self.result = [row]
        elif "INSERT INTO agent_source_event_receipts" in sql:
            assert rows.in_transaction
            row = dict(
                zip(
                    (
                        "tenant_id",
                        "receipt_id",
                        "store_id",
                        "source",
                        "source_row_id",
                        "business_date",
                        "actor_ref",
                        "payload_hash",
                    ),
                    params,
                    strict=True,
                )
            )
            assert row["tenant_id"] == _TENANT and row["store_id"] == _STORE
            assert row["source"] == "schedule.vacancy_replies" and row["actor_ref"] == _ACTOR
            source = next(item for item in rows.artifacts if item["id"] == row["source_row_id"])
            assert source["artifact_kind"] in {
                "candidate_response",
                "withdrawal",
                "employee_objection",
            }
            assert source["subject_staff_id"] == source["actor_id"] == _ACTOR
            assert row["business_date"] == rows.vacancy["shift_start_at"].date()
            assert len(row["payload_hash"]) == 64
            row.update(status="pending", claim_generation=0, attempts=0)
            rows.source_receipts.append(row)
            self.result = []
        elif "artifact_kind='candidate_response'" in sql:
            self.result = [
                row
                for row in reversed(rows.artifacts)
                if row["artifact_kind"] == "candidate_response"
                and row["subject_staff_id"] == _ACTOR
            ][:1]
        elif "artifact_kind IN" in sql:
            self.result = list(rows.artifacts)
        else:
            raise AssertionError(f"unexpected unit cursor query: {sql}")
        return self

    def fetchone(self):
        return self.result[0] if self.result else None

    def fetchall(self):
        return self.result


def service(rows):
    result = PostgresScheduleService(rows.connect, clock=lambda: _NOW)
    result._rank_candidates = Mock(
        side_effect=lambda *_args: (
            (SimpleNamespace(staff_id=_ACTOR, eligible=rows.eligible, hard_evidence=()),),
            rows.watermark,
            {},
        )
    )
    result._case_projector = SimpleNamespace(transition=Mock(), transition_in_transaction=Mock())
    return result


def response(api, rows, *, value="available", note=None, key="own-reply"):
    return api.submit_vacancy_response(
        _IDENTITY,
        vacancy_id=rows.vacancy["id"],
        body=VacancyResponseBody(response=value, note=note, idempotency_key=key),
    )


@pytest.mark.parametrize("operation", ["read", "response", "withdrawal", "objection"])
def test_unrelated_current_member_cannot_use_any_self_request(operation):
    rows = AuthorityRows(related=False)
    api = service(rows)
    with pytest.raises(PermissionDenied):
        if operation == "read":
            api.vacancy_self_status(_IDENTITY, vacancy_id=rows.vacancy["id"])
        elif operation == "response":
            response(api, rows, value="unavailable")
        elif operation == "withdrawal":
            api.withdraw_vacancy_response(
                _IDENTITY,
                vacancy_id=rows.vacancy["id"],
                body=VacancyWithdrawalBody(reason="withdraw", idempotency_key="own-withdraw"),
            )
        else:
            api.create_vacancy_objection(
                _IDENTITY,
                vacancy_id=rows.vacancy["id"],
                body=VacancyObjectionBody(reason="review", idempotency_key="own-objection"),
            )
    assert rows.artifacts == []
    api._case_projector.transition.assert_not_called()
    api._case_projector.transition_in_transaction.assert_not_called()


@pytest.mark.parametrize("value", ["available", "unavailable", "question"])
def test_affected_staff_has_no_candidate_response_action(value):
    rows = AuthorityRows(affected=True)
    api = service(rows)
    assert (
        "submit_response"
        not in api.vacancy_self_status(_IDENTITY, vacancy_id=rows.vacancy["id"]).available_actions
    )
    with pytest.raises(PermissionDenied):
        response(api, rows, value=value)
    assert rows.artifacts == []


@pytest.mark.parametrize("value", ["unavailable", "question"])
def test_related_ineligible_candidate_may_reply_without_a_private_reason(value):
    rows = AuthorityRows(eligible=False)
    artifact = response(service(rows), rows, value=value)
    assert artifact.payload["response"] == value
    assert artifact.payload["note"] is None
    assert artifact.external_effect_count == 0


def test_new_available_reply_still_checks_current_constraints():
    rows = AuthorityRows()
    rows.eligible = False
    with pytest.raises(InvalidValue, match="full constraint"):
        response(service(rows), rows)
    assert rows.artifacts == []


def test_exact_response_replay_survives_changed_inputs_without_new_revalidation():
    rows = AuthorityRows()
    api = service(rows)
    first = response(api, rows)
    rows.watermark = "d" * 64
    rows.eligible = False
    replay = response(api, rows)
    assert replay == first
    assert replay.payload_hash == canonical_payload_hash(rows.artifacts[0]["payload"])
    assert len(rows.artifacts) == 1
    assert api._rank_candidates.call_count == 1
    api._case_projector.transition.assert_not_called()


@pytest.mark.parametrize("revoked", ["membership", "relatedness"])
def test_replay_rechecks_current_human_authority(revoked):
    rows = AuthorityRows()
    api = service(rows)
    response(api, rows)
    if revoked == "membership":
        rows.active = False
    else:
        rows.snapshot["payload"]["candidates"] = []
    with pytest.raises(PermissionDenied):
        response(api, rows)
    assert len(rows.artifacts) == 1


@pytest.mark.parametrize("change", [{"value": "unavailable"}, {"note": "different"}])
def test_the_same_key_cannot_change_the_human_command(change):
    rows = AuthorityRows()
    api = service(rows)
    response(api, rows)
    with pytest.raises(InvalidValue, match="binding"):
        response(api, rows, **change)
    assert len(rows.artifacts) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("store_id", "another-store"),
        ("vacancy_id", "another-vacancy"),
        ("subject_staff_id", "another-staff"),
        ("actor_id", "another-actor"),
        ("actor_role", "owner"),
        ("artifact_kind", "employee_objection"),
    ],
)
def test_receipt_key_is_bound_to_store_vacancy_subject_actor_and_artifact(field, value):
    rows = AuthorityRows()
    api = service(rows)
    response(api, rows)
    rows.artifacts[0][field] = value
    with pytest.raises(InvalidValue, match="binding"):
        response(api, rows)
    assert len(rows.artifacts) == 1


@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
def test_exact_command_replay_creates_no_new_artifact_or_case_transition(operation):
    rows = AuthorityRows()
    api = service(rows)
    response(api, rows)
    if operation == "withdrawal":
        method, body = (
            api.withdraw_vacancy_response,
            VacancyWithdrawalBody(reason="withdraw", idempotency_key="self-next"),
        )
    else:
        method, body = (
            api.create_vacancy_objection,
            VacancyObjectionBody(
                reason="review", evidence_refs=("schedule:own",), idempotency_key="self-next"
            ),
        )
    first = method(_IDENTITY, vacancy_id=rows.vacancy["id"], body=body)
    replay = method(_IDENTITY, vacancy_id=rows.vacancy["id"], body=body)
    assert replay == first
    assert len(rows.artifacts) == 2
    api._case_projector.transition.assert_not_called()
    api._case_projector.transition_in_transaction.assert_called_once()


@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
def test_new_self_artifact_projects_case_before_committing_on_the_same_cursor(operation):
    rows = AuthorityRows()
    api = service(rows)
    response(api, rows)
    before_transactions = list(rows.transactions)

    def project(cur, projection, scope, **kwargs):
        assert rows.in_transaction
        assert cur is rows.last_cursor
        assert rows.transactions == before_transactions
        assert scope.tenant_id == _TENANT
        assert projection.source_ref == f"schedule-vacancy:{rows.vacancy['id']}"
        artifact = rows.artifacts[-1]
        assert projection.source_watermark.endswith(f"vacancy-artifact:{artifact['id']}")
        assert kwargs["actor_ref"] == _ACTOR
        assert kwargs["occurred_at"] == artifact["created_at"]

    api._case_projector.transition_in_transaction.side_effect = project
    if operation == "withdrawal":
        result = api.withdraw_vacancy_response(
            _IDENTITY,
            vacancy_id=rows.vacancy["id"],
            body=VacancyWithdrawalBody(reason="withdraw", idempotency_key="atomic-withdraw"),
        )
    else:
        result = api.create_vacancy_objection(
            _IDENTITY,
            vacancy_id=rows.vacancy["id"],
            body=VacancyObjectionBody(
                reason="review", evidence_refs=("schedule:own",), idempotency_key="atomic-object"
            ),
        )
    assert result.id == rows.artifacts[-1]["id"]
    assert rows.transactions == [*before_transactions, "commit"]
    api._case_projector.transition_in_transaction.assert_called_once()
    api._case_projector.transition.assert_not_called()


@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
def test_case_projection_failure_rolls_back_artifact_and_retry_is_a_new_atomic_command(operation):
    rows = AuthorityRows()
    api = service(rows)
    response(api, rows)
    api._case_projector.transition.side_effect = RuntimeError("Case persistence failed")
    api._case_projector.transition_in_transaction.side_effect = RuntimeError(
        "Case persistence failed"
    )
    if operation == "withdrawal":
        method, body = (
            api.withdraw_vacancy_response,
            VacancyWithdrawalBody(reason="withdraw", idempotency_key="retry-atomic"),
        )
    else:
        method, body = (
            api.create_vacancy_objection,
            VacancyObjectionBody(
                reason="review", evidence_refs=("schedule:own",), idempotency_key="retry-atomic"
            ),
        )
    with pytest.raises(RuntimeError, match="Case persistence failed"):
        method(_IDENTITY, vacancy_id=rows.vacancy["id"], body=body)
    assert len(rows.artifacts) == 1
    assert rows.transactions[-1] == "rollback"
    api._case_projector.transition_in_transaction.side_effect = None
    api._case_projector.transition.side_effect = None
    saved = method(_IDENTITY, vacancy_id=rows.vacancy["id"], body=body)
    assert saved.id == rows.artifacts[-1]["id"]
    assert len(rows.artifacts) == 2
    assert rows.transactions[-1] == "commit"
    assert api._case_projector.transition_in_transaction.call_count == 2
    replay = method(_IDENTITY, vacancy_id=rows.vacancy["id"], body=body)
    assert replay == saved
    assert api._case_projector.transition_in_transaction.call_count == 2


class TransactionCaseRepository:
    """The real projector writes Case/events into the caller's rollback snapshot."""

    def __init__(self, rows):
        self.rows = rows
        self.failed_target = None
        self.attempted_states = []

    def _scope(self, cur, scope, store_id):
        assert self.rows.in_transaction and cur is self.rows.last_cursor
        assert scope.tenant_id == _TENANT and store_id == _STORE

    def create_in_transaction(self, cur, change, scope, *, store_id):
        self._scope(cur, scope, store_id)
        if self.rows.case is None:
            self.rows.case = change.case
            self.rows.case_events.append(change.event)
        return self.rows.case

    def lock_in_transaction(self, cur, case_id, scope, *, store_id):
        self._scope(cur, scope, store_id)
        assert self.rows.case.case_id == case_id
        return self.rows.case

    def compare_and_set_in_transaction(self, cur, change, expected_version, scope, *, store_id):
        self._scope(cur, scope, store_id)
        assert self.rows.case.version == expected_version
        self.attempted_states.append(change.case.lifecycle)
        if change.case.lifecycle is self.failed_target:
            raise RuntimeError("intermediate Case write failed")
        self.rows.case = change.case
        self.rows.case_events.append(change.event)
        return self.rows.case


def atomic_service(rows):
    api = service(rows)
    repository = TransactionCaseRepository(rows)
    projector = object.__new__(PostgresFeatureCaseProjector)
    projector._repository = repository
    api._case_projector = projector
    return api, repository


def self_command(api, rows, operation, key):
    if operation == "withdrawal":
        return api.withdraw_vacancy_response(
            _IDENTITY,
            vacancy_id=rows.vacancy["id"],
            body=VacancyWithdrawalBody(reason="withdraw", idempotency_key=key),
        )
    return api.create_vacancy_objection(
        _IDENTITY,
        vacancy_id=rows.vacancy["id"],
        body=VacancyObjectionBody(
            reason="review", evidence_refs=("schedule:own",), idempotency_key=key
        ),
    )


def test_intermediate_case_failure_rolls_back_creation_events_and_source_before_retry():
    rows = AuthorityRows()
    api, repository = atomic_service(rows)
    response(api, rows)
    before_artifacts = deepcopy(rows.artifacts)
    before_receipts = deepcopy(rows.source_receipts)
    repository.failed_target = CaseLifecycle.NEEDS_TAKEOVER
    with pytest.raises(RuntimeError, match="intermediate Case write failed"):
        self_command(api, rows, "objection", "u08:intermediate-retry")
    assert repository.attempted_states == [CaseLifecycle.ASSESSING, CaseLifecycle.NEEDS_TAKEOVER]
    assert rows.artifacts == before_artifacts
    assert rows.source_receipts == before_receipts
    assert rows.case is None and rows.case_events == []
    assert rows.transactions[-1] == "rollback"

    repository.failed_target = None
    receipt = self_command(api, rows, "objection", "u08:intermediate-retry")
    assert rows.case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
    assert rows.case.version == 3
    assert len(rows.case_events) == 3
    assert rows.case.evidence_refs[-1] == "schedule:own"
    before = deepcopy((rows.artifacts, rows.case, rows.case_events))
    replay = self_command(api, rows, "objection", "u08:intermediate-retry")
    assert replay == receipt
    assert (rows.artifacts, rows.case, rows.case_events) == before
    assert len(repository.attempted_states) == 4


def case_in_state(rows, lifecycle):
    """All ten states come from the unchanged production graph, including real completion."""
    rows.case = None
    rows.case_events.clear()
    if lifecycle is None:
        return
    change = project_feature_case(
        _vacancy_case_projection(_IDENTITY, rows.vacancy),
        actor_type="product_user",
        actor_ref=_ACTOR,
    )
    rows.case = change.case
    rows.case_events.append(change.event)
    paths = {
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
    for target in paths[lifecycle]:
        change = transition_manager_case(
            case=rows.case,
            expected_tenant_id=_TENANT,
            expected_store_id=_STORE,
            target=target,
            event_id=str(uuid4()),
            idempotency_key=f"test:seed:{target.value}",
            actor_type="product_user",
            actor_ref=_ACTOR,
            occurred_at=_NOW,
            approval_ref="approval:test:existing"
            if target is CaseLifecycle.AWAITING_APPROVAL
            else None,
            run_refs=("run:historical-plan",) if target is CaseLifecycle.PLANNED else (),
            outbox_refs=("outbox:historical-request",) if target is CaseLifecycle.PLANNED else (),
            completion_contract=CompletionContract(human_attestation_required=True)
            if target is CaseLifecycle.RESOLVED
            else None,
            completion_evidence=CompletionEvidence(human_attestation_ref="attestation:test:done")
            if target is CaseLifecycle.RESOLVED
            else None,
        )
        rows.case = change.case
        rows.case_events.append(change.event)
    assert rows.case.lifecycle is lifecycle


@pytest.mark.parametrize("lifecycle", [None, *CaseLifecycle])
@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
def test_all_current_case_states_align_new_self_commands_with_advertised_actions(
    lifecycle, operation
):
    rows = AuthorityRows()
    api, _repository = atomic_service(rows)
    response(api, rows)
    case_in_state(rows, lifecycle)
    before = deepcopy((rows.artifacts, rows.case, rows.case_events))
    action = "withdraw_response" if operation == "withdrawal" else "submit_objection"
    status = api.vacancy_self_status(_IDENTITY, vacancy_id=rows.vacancy["id"])
    assert (rows.artifacts, rows.case, rows.case_events) == before, "GET never creates a Case"
    if lifecycle in {CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED}:
        assert action not in status.available_actions
        with pytest.raises(ScheduleVersionConflict):
            self_command(api, rows, operation, "u08:new-terminal")
        assert (rows.artifacts, rows.case, rows.case_events) == before
        return
    assert action in status.available_actions
    receipt = self_command(api, rows, operation, "u08:phase-a-new")
    target = (
        CaseLifecycle.ASSESSING
        if operation == "withdrawal"
        and lifecycle in {None, CaseLifecycle.DETECTED, CaseLifecycle.ASSESSING}
        else CaseLifecycle.NEEDS_TAKEOVER
    )
    assert rows.case.lifecycle is target
    assert len(rows.artifacts) == len(before[0]) + 1
    assert receipt.external_effect_count == 0 and receipt.effect_capability == "PROPOSAL_ONLY"
    assert receipt.payload_hash == canonical_payload_hash(receipt.payload)
    if before[1] is not None:
        for field in ("run_refs", "approval_refs", "outbox_refs", "receipt_refs"):
            assert getattr(rows.case, field) == getattr(before[1], field)
        if lifecycle is target:
            assert rows.case == before[1] and rows.case_events == before[2]
        else:
            legal_steps = (
                2 if lifecycle is CaseLifecycle.DETECTED and operation == "objection" else 1
            )
            assert rows.case.version == before[1].version + legal_steps
    if operation == "withdrawal":
        assert receipt.payload["vacancy_reopened"] is (target is CaseLifecycle.ASSESSING)
        assert receipt.payload["review_required"] is (target is CaseLifecycle.NEEDS_TAKEOVER)


def http_client(api):
    app = FastAPI()
    app.include_router(
        create_schedule_router(identity_resolver=lambda _token: _IDENTITY, service=api)
    )
    return TestClient(app)


def post_self(client, rows, operation, *, key="u08:http-command", reason=None):
    body = {
        "reason": reason or ("withdraw" if operation == "withdrawal" else "review"),
        "idempotency_key": key,
    }
    if operation == "objection":
        body["evidence_refs"] = ["schedule:own"]
    plural = "withdrawals" if operation == "withdrawal" else "objections"
    return client.post(
        f"/v1/vacancies/{rows.vacancy['id']}/{plural}/me",
        headers={"Authorization": "Bearer staff"},
        json=body,
    )


@pytest.mark.parametrize("lifecycle", [CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED])
@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
def test_new_terminal_command_is_actual_http_409_with_no_source_or_case_write(lifecycle, operation):
    rows = AuthorityRows()
    api, _ = atomic_service(rows)
    response(api, rows)
    case_in_state(rows, lifecycle)
    before = deepcopy((rows.artifacts, rows.case, rows.case_events))
    result = post_self(http_client(api), rows, operation)
    assert result.status_code == 409 and result.json() == {"detail": "schedule_version_conflict"}
    assert (rows.artifacts, rows.case, rows.case_events) == before
    assert rows.transactions[-1] == "rollback"


@pytest.mark.parametrize("lifecycle", [CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED])
@pytest.mark.parametrize("latest_response", [None, "unavailable", "question"])
def test_terminal_new_withdrawal_is_409_before_nonterminal_response_preconditions(
    lifecycle, latest_response
):
    rows = AuthorityRows()
    api, _ = atomic_service(rows)
    if latest_response is not None:
        response(api, rows, value=latest_response)
    case_in_state(rows, lifecycle)
    before = deepcopy((rows.artifacts, rows.case, rows.case_events))
    result = post_self(http_client(api), rows, "withdrawal")
    assert result.status_code == 409
    assert (rows.artifacts, rows.case, rows.case_events) == before


@pytest.mark.parametrize("lifecycle", [CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED])
@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
def test_exact_receipt_replay_in_terminal_case_has_no_new_case_read_or_effect(lifecycle, operation):
    rows = AuthorityRows()
    api, _ = atomic_service(rows)
    response(api, rows)
    receipt = self_command(api, rows, operation, "u08:terminal-replay")
    case_in_state(rows, lifecycle)
    before = deepcopy((rows.artifacts, rows.case, rows.case_events, rows.case_reads))
    result = post_self(http_client(api), rows, operation, key="u08:terminal-replay")
    assert result.status_code == 201 and result.json()["payload_hash"] == receipt.payload_hash
    assert result.json()["payload"] == receipt.payload
    assert (rows.artifacts, rows.case, rows.case_events, rows.case_reads) == before


@pytest.mark.parametrize("invalid", ["revoked", "different_reason"])
@pytest.mark.parametrize("lifecycle", [CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED])
@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
def test_terminal_replay_still_requires_current_authority_and_exact_immutable_command(
    invalid, lifecycle, operation
):
    rows = AuthorityRows()
    api, _ = atomic_service(rows)
    response(api, rows)
    self_command(api, rows, operation, "u08:terminal-bound-replay")
    case_in_state(rows, lifecycle)
    rows.active = invalid != "revoked"
    before = deepcopy((rows.artifacts, rows.case, rows.case_events))
    result = post_self(
        http_client(api),
        rows,
        operation,
        key="u08:terminal-bound-replay",
        reason="different" if invalid == "different_reason" else None,
    )
    assert result.status_code == (403 if invalid == "revoked" else 422)
    assert (rows.artifacts, rows.case, rows.case_events) == before


@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
def test_legacy_receipt_replay_does_not_backfill_missing_case(operation):
    rows = AuthorityRows()
    api, repository = atomic_service(rows)
    response(api, rows)
    receipt = self_command(api, rows, operation, "u08:legacy-replay")
    rows.case = None
    rows.case_events.clear()
    before_attempts = list(repository.attempted_states)
    assert self_command(api, rows, operation, "u08:legacy-replay") == receipt
    assert rows.case is None and rows.case_events == []
    assert repository.attempted_states == before_attempts


@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
def test_legacy_receipt_keeps_old_payload_and_hash_despite_new_current_state_policy(operation):
    rows = AuthorityRows()
    api, _ = atomic_service(rows)
    response(api, rows)
    self_command(api, rows, operation, "u08:legacy-stored-payload")
    stored = rows.artifacts[-1]
    if operation == "withdrawal":
        stored["payload"] = {
            key: value for key, value in stored["payload"].items() if key != "review_required"
        }
        assert stored["payload"]["vacancy_reopened"] is True
    stored["payload_hash"] = canonical_payload_hash(stored["payload"])
    case_in_state(rows, CaseLifecycle.PLANNED)
    before = deepcopy((rows.artifacts, rows.case, rows.case_events, rows.case_reads))
    receipt = self_command(api, rows, operation, "u08:legacy-stored-payload")
    assert receipt.payload == stored["payload"] and receipt.payload_hash == stored["payload_hash"]
    assert (rows.artifacts, rows.case, rows.case_events, rows.case_reads) == before


def test_withdrawn_self_status_allows_exact_receipt_replay_but_rejects_a_new_withdrawal_key():
    rows = AuthorityRows()
    api, _ = atomic_service(rows)
    original = response(api, rows, key="u08:source-state:initial-response")
    case_in_state(rows, CaseLifecycle.ASSESSING)
    client = http_client(api)
    first = post_self(client, rows, "withdrawal", key="u08:source-state:A")
    assert first.status_code == 201
    assert first.json()["payload"]["withdrawn_response_id"] == original.id
    assert first.json()["payload_hash"] == canonical_payload_hash(first.json()["payload"])
    before = deepcopy((rows.artifacts, rows.case, rows.case_events))

    status = client.get(
        f"/v1/vacancies/{rows.vacancy['id']}/me", headers={"Authorization": "Bearer staff"}
    )
    assert status.status_code == 200
    assert status.json()["data"]["response_state"] == "withdrawn"
    assert "withdraw_response" not in status.json()["available_actions"]
    assert (rows.artifacts, rows.case, rows.case_events) == before
    replay = post_self(client, rows, "withdrawal", key="u08:source-state:A")
    assert replay.status_code == 201 and replay.json() == first.json()
    assert (rows.artifacts, rows.case, rows.case_events) == before

    duplicate = post_self(client, rows, "withdrawal", key="u08:source-state:B")
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json() == {"detail": "schedule_version_conflict"}
    assert (rows.artifacts, rows.case, rows.case_events) == before


def test_a_new_available_response_can_be_withdrawn_without_rewriting_the_old_receipt():
    rows = AuthorityRows()
    api, _ = atomic_service(rows)
    response(api, rows, key="u08:source-state:initial-response")
    case_in_state(rows, CaseLifecycle.ASSESSING)
    client = http_client(api)
    first = post_self(client, rows, "withdrawal", key="u08:source-state:A")
    assert first.status_code == 201
    after_first = deepcopy((rows.artifacts, rows.case, rows.case_events))
    status = client.get(
        f"/v1/vacancies/{rows.vacancy['id']}/me", headers={"Authorization": "Bearer staff"}
    )
    assert status.json()["data"]["response_state"] == "withdrawn"
    assert "withdraw_response" not in status.json()["available_actions"]
    assert "submit_response" in status.json()["available_actions"]

    replacement = client.post(
        f"/v1/vacancies/{rows.vacancy['id']}/responses/me",
        headers={"Authorization": "Bearer staff"},
        json={"response": "available", "idempotency_key": "u08:source-state:C"},
    )
    assert replacement.status_code == 201
    status = client.get(
        f"/v1/vacancies/{rows.vacancy['id']}/me", headers={"Authorization": "Bearer staff"}
    )
    assert status.json()["data"]["response_state"] == "available"
    assert "withdraw_response" in status.json()["available_actions"]
    second = post_self(client, rows, "withdrawal", key="u08:source-state:D")
    assert second.status_code == 201
    assert second.json()["id"] != first.json()["id"]
    assert second.json()["payload"]["withdrawn_response_id"] == replacement.json()["id"]
    assert second.json()["payload_hash"] == canonical_payload_hash(second.json()["payload"])
    assert rows.artifacts[: len(after_first[0])] == after_first[0]
    assert len(rows.artifacts) == len(after_first[0]) + 2
    assert (rows.case, rows.case_events) == after_first[1:]
    after_second = deepcopy((rows.artifacts, rows.case, rows.case_events))
    replay = post_self(client, rows, "withdrawal", key="u08:source-state:A")
    assert replay.status_code == 201 and replay.json() == first.json()
    assert (rows.artifacts, rows.case, rows.case_events) == after_second
    status = client.get(
        f"/v1/vacancies/{rows.vacancy['id']}/me", headers={"Authorization": "Bearer staff"}
    )
    assert status.json()["data"]["response_state"] == "withdrawn"
    assert "withdraw_response" not in status.json()["available_actions"]


@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
def test_post_case_authority_loss_rolls_back_staged_source_case_and_events(operation):
    rows = AuthorityRows()
    api, repository = atomic_service(rows)
    response(api, rows)
    case_in_state(rows, CaseLifecycle.PLANNED)
    before = deepcopy((rows.artifacts, rows.case, rows.case_events))
    before_transactions = list(rows.transactions)
    before_receipts = deepcopy(rows.source_receipts)
    transition = api._case_projector.transition_in_transaction
    staged = []

    def finish_case_then_lose_authority(cur, projection, scope, **kwargs):
        result = transition(cur, projection, scope, **kwargs)
        assert rows.in_transaction and cur is rows.last_cursor
        assert rows.transactions == before_transactions
        assert len(rows.artifacts) == len(before[0]) + 1
        assert rows.artifacts[-1]["artifact_kind"] == (
            "withdrawal" if operation == "withdrawal" else "employee_objection"
        )
        assert result is rows.case
        assert rows.case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
        assert rows.case.version == before[1].version + 1
        assert len(rows.case_events) == len(before[2]) + 1
        staged.append(rows.artifacts[-1]["id"])
        # A separate revoker's committed current authority survives rollback
        # of this command's source/Case writes. The real helper is not patched.
        rows.active = False
        return result

    api._case_projector.transition_in_transaction = finish_case_then_lose_authority
    with pytest.raises(PermissionDenied, match="active employee membership"):
        self_command(api, rows, operation, "u08:r1:post-case-authority-loss")

    assert len(staged) == 1
    assert repository.attempted_states == [CaseLifecycle.NEEDS_TAKEOVER]
    assert not rows.active
    assert (rows.artifacts, rows.case, rows.case_events) == before
    assert rows.transactions == [*before_transactions, "rollback"]
    assert rows.source_receipts == before_receipts


class CommittedSourceRows(AuthorityRows):
    """Other committed source facts are outside this command's rollback snapshot."""

    def __init__(self):
        super().__init__()
        self.other_committed_artifacts = []

    def cursor(self, **_kwargs):
        self.last_cursor = CommittedSourceCursor(self)
        return nullcontext(self.last_cursor)


class CommittedSourceCursor(Cursor):
    def execute(self, sql, params=()):
        super().execute(sql, params)
        if "FROM schedule_vacancy_artifacts" in sql and "artifact_kind IN" in sql:
            history = [
                row
                for row in [*self.rows.artifacts, *self.rows.other_committed_artifacts]
                if row["tenant_id"] == _TENANT
                and row["store_id"] == _STORE
                and row["vacancy_id"] == self.rows.vacancy["id"]
                and row["subject_staff_id"] == _ACTOR
                and row["artifact_kind"] in {"candidate_response", "withdrawal"}
            ]
            self.result = sorted(history, key=lambda row: (row["created_at"], str(row["id"])))
            if "payload_hash" not in sql.split("FROM", 1)[0]:
                # Match the initial production SELECT: stored hash is not selected.
                self.result = [
                    {
                        field: row[field]
                        for field in ("id", "artifact_kind", "payload", "created_at")
                    }
                    for row in self.result
                ]
        return self


@pytest.mark.parametrize(
    ("change", "lifecycle"),
    [
        ("another_withdrawal", CaseLifecycle.ASSESSING),
        ("new_available_response", CaseLifecycle.PLANNED),
    ],
)
def test_post_case_source_change_is_http_409_and_rolls_back_only_this_command(change, lifecycle):
    rows = CommittedSourceRows()
    api, repository = atomic_service(rows)
    available = response(api, rows)
    case_in_state(rows, lifecycle)
    before = deepcopy((rows.artifacts, rows.case, rows.case_events))
    before_transactions = list(rows.transactions)
    transition = api._case_projector.transition_in_transaction
    staged_ids = []

    def finish_case_then_commit_other_source(cur, projection, scope, **kwargs):
        result = transition(cur, projection, scope, **kwargs)
        assert rows.in_transaction and cur is rows.last_cursor
        assert rows.transactions == before_transactions
        assert len(rows.artifacts) == len(before[0]) + 1
        staged = rows.artifacts[-1]
        assert staged["artifact_kind"] == "withdrawal"
        assert staged["payload"]["withdrawn_response_id"] == available.id
        assert staged["payload_hash"] == canonical_payload_hash(staged["payload"])
        assert result is rows.case
        if lifecycle is CaseLifecycle.PLANNED:
            assert rows.case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
            assert rows.case.version == before[1].version + 1
            assert len(rows.case_events) == len(before[2]) + 1
        else:
            assert rows.case == before[1] and rows.case_events == before[2]
        staged_ids.append(staged["id"])

        other = deepcopy(staged if change == "another_withdrawal" else before[0][-1])
        other.update(
            id=str(uuid4()),
            idempotency_key=f"u08:r2:independently-committed:{change}",
            created_at=_NOW + timedelta(seconds=1),
        )
        if change == "new_available_response":
            # Equal payload/hash still identifies a different immutable response C.
            assert other["id"] != available.id
            assert other["payload"] == before[0][-1]["payload"]
            assert other["payload_hash"] == before[0][-1]["payload_hash"]
        rows.other_committed_artifacts.append(other)
        return result

    api._case_projector.transition_in_transaction = finish_case_then_commit_other_source
    result = post_self(http_client(api), rows, "withdrawal", key=f"u08:r2:waiting:{change}")

    assert result.status_code == 409 and result.json() == {"detail": "schedule_version_conflict"}
    assert len(staged_ids) == 1
    assert rows.active
    assert (rows.artifacts, rows.case, rows.case_events) == before
    assert rows.transactions == [*before_transactions, "rollback"]
    assert repository.attempted_states == (
        [CaseLifecycle.NEEDS_TAKEOVER] if lifecycle is CaseLifecycle.PLANNED else []
    )
    assert len(rows.other_committed_artifacts) == 1
    committed = rows.other_committed_artifacts[0]
    assert committed["id"] not in staged_ids
    assert committed["payload_hash"] == canonical_payload_hash(committed["payload"])
    assert committed["artifact_kind"] == (
        "withdrawal" if change == "another_withdrawal" else "candidate_response"
    )
    assert before[1].run_refs == rows.case.run_refs
    assert before[1].outbox_refs == rows.case.outbox_refs


# Final authority error translation is a service/transaction boundary here.
# The separate actual PG schedules own lock acquisition and commit ordering.
def _driver_authority_error(kind):
    from psycopg import errors

    return getattr(errors, kind)("synthetic authority statement failure")


def _observe_authority_error(rows, api, monkeypatch, error, *, phase):
    rows.authority_phase = "initial"
    calls = []
    original_transition = api._case_projector.transition_in_transaction

    class ErrorCursor(Cursor):
        def execute(self, sql, params=()):
            if "FROM tenant_memberships" in sql:
                calls.append((rows.authority_phase, self))
                if rows.authority_phase == phase:
                    raise error
            return super().execute(sql, params)

    def cursor(**_kwargs):
        rows.last_cursor = ErrorCursor(rows)
        return nullcontext(rows.last_cursor)

    def after_actual_projection(cur, *args, **kwargs):
        result = original_transition(cur, *args, **kwargs)
        assert rows.in_transaction and cur is rows.last_cursor
        assert rows.case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
        rows.authority_phase = "final"
        return result

    monkeypatch.setattr(rows, "cursor", cursor)
    monkeypatch.setattr(api._case_projector, "transition_in_transaction", after_actual_projection)
    return calls


@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
def test_only_final_authority_nowait_error_maps_conflict_and_rolls_back_same_transaction(
    operation, monkeypatch
):
    rows = AuthorityRows()
    api, _ = atomic_service(rows)
    response(api, rows)
    case_in_state(rows, CaseLifecycle.PLANNED)
    before = deepcopy((rows.artifacts, rows.case, rows.case_events))
    error = _driver_authority_error("LockNotAvailable")
    calls = _observe_authority_error(rows, api, monkeypatch, error, phase="final")
    with pytest.raises(ScheduleVersionConflict) as caught:
        self_command(api, rows, operation, "u08:final-native-lock-conflict")
    assert caught.value.__cause__ is error and error.sqlstate == "55P03"
    assert [phase for phase, _cur in calls] == ["initial", "final"]
    assert calls[0][1] is calls[1][1] is rows.last_cursor
    assert (rows.artifacts, rows.case, rows.case_events) == before
    assert rows.transactions[-1] == "rollback"


@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
@pytest.mark.parametrize("kind", ["DeadlockDetected", "QueryCanceled", "InsufficientPrivilege"])
def test_final_authority_other_driver_errors_propagate_and_roll_back(operation, kind, monkeypatch):
    rows = AuthorityRows()
    api, _ = atomic_service(rows)
    response(api, rows)
    case_in_state(rows, CaseLifecycle.PLANNED)
    before = deepcopy((rows.artifacts, rows.case, rows.case_events))
    error = _driver_authority_error(kind)
    calls = _observe_authority_error(rows, api, monkeypatch, error, phase="final")
    with pytest.raises(type(error)) as caught:
        self_command(api, rows, operation, "u08:final-other-driver-error")
    assert caught.value is error
    assert [phase for phase, _cur in calls] == ["initial", "final"]
    assert (rows.artifacts, rows.case, rows.case_events) == before
    assert rows.transactions[-1] == "rollback"


@pytest.mark.parametrize("operation", ["withdrawal", "objection"])
@pytest.mark.parametrize("replay", [False, True])
def test_initial_or_replay_plain_authority_error_keeps_native_error(operation, replay, monkeypatch):
    rows = AuthorityRows()
    api, _ = atomic_service(rows)
    response(api, rows)
    case_in_state(rows, CaseLifecycle.PLANNED)
    key = "u08:initial-native-lock-error"
    if replay:
        self_command(api, rows, operation, key)
    before = deepcopy((rows.artifacts, rows.case, rows.case_events))
    error = _driver_authority_error("LockNotAvailable")
    calls = _observe_authority_error(rows, api, monkeypatch, error, phase="initial")
    with pytest.raises(type(error)) as caught:
        self_command(api, rows, operation, key)
    assert caught.value is error and error.sqlstate == "55P03"
    assert [phase for phase, _cur in calls] == ["initial"]
    assert (rows.artifacts, rows.case, rows.case_events) == before
    assert rows.transactions[-1] == "rollback"
