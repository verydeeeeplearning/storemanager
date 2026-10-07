"""PLAN68 rounds 4.2: the round child enters monitoring with the frozen plan as its head.

The round transaction opens the child, records the round, moves the child to monitoring with
its recheck promise, and appends and selects a copy of the plan frozen at acceptance (D1).
A drifted policy or runtime, or a review without a frozen plan, goes to a person instead.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from psycopg.errors import (
    CheckViolation,
    ForeignKeyViolation,
    InsufficientPrivilege,
    InvalidTextRepresentation,
)
from psycopg.types.json import Jsonb
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.manager_responsibility_decision import (
    ManagerResponsibilityRoundDecision,
)
from src.domain.services.manager_responsibility_round import ROUND_FIRST_RECHECK_DELAY
from src.infrastructure.persistence import manager_responsibility_round_store as round_store
from src.infrastructure.persistence.manager_decision_repository import (
    PostgresManagerDecisionRepository,
)
from src.infrastructure.persistence.manager_decision_repository import _payload as decision_payload
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

from test.integration import test_manager_recurring_preview_pg as preview_test
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import FixedModelGateway, _count
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recurring_acceptance_pg import accepted_parent
from test.integration.test_manager_recurring_acceptance_pg import declared_window as declared_window
from test.integration.test_manager_recurring_acceptance_pg import recurring_api as recurring_api
from test.integration.test_manager_responsibility_rounds_pg import (
    ACTIVE_PARENT_WAKEUPS,
    default_worker,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]

#: Fields the round sets for the child; every other field is the frozen plan's own value.
COPY_FIELDS = (
    "decision_id",
    "subject_kind",
    "subject_id",
    "subject_version",
    "decision_version",
    "created_at",
    "supersedes_decision_id",
    "confidence_basis",
    "expected_result_ref",
    "arguments_ref",
    "wait_condition_ref",
    "basis",
    "next_check_at",
    "round_handoff_ref",
)


def _without(payload, names=COPY_FIELDS):
    return {key: value for key, value in payload.items() if key not in names}


def _one(env, sql, *params):
    rows = env["admin"].execute(sql, params).fetchall()
    assert len(rows) == 1, rows
    return rows[0]


def _claim(env, commitment_id):
    return _one(env, "SELECT * FROM agent_wakeup_claims WHERE commitment_id=%s", commitment_id)


class PlanGateway(FixedModelGateway):
    """Test-only model: the plan stage answers with the given action instead of a proposal."""

    def __init__(self, plan: dict[str, Any], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.plan = plan

    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        response = super().complete(request, policy, budget)
        (call,) = response.tool_calls
        if call.name != "ManagerNextActionOutput":
            return response
        plan = {**call.arguments, **self.plan}
        if plan["action_kind"] == "recheck":
            plan["next_check_at"] = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
        return SimpleNamespace(
            decision=response.decision,
            output_ref=response.output_ref,
            tool_calls=(replace(call, arguments=plan),),
        )


PLANS = {
    "propose_action": {},
    "recheck": {"action_kind": "recheck", "reason_code": "recheck_due"},
    "wait": {"action_kind": "wait", "reason_code": "await_event", "wait_condition": "new_evidence"},
    "compute": {
        "action_kind": "compute",
        "tool_name": "manager_margin_compute",
        "reason_code": "evidence_complete",
    },
}


@pytest.fixture
def planned(request, monkeypatch):
    """Requested before ``recurring_api`` so its gateway answers the plan stage with this kind."""
    plan = PLANS[request.param]
    monkeypatch.setattr(
        preview_test, "FixedModelGateway", lambda **kwargs: PlanGateway(plan, **kwargs)
    )
    return request.param


@pytest.mark.parametrize("planned", list(PLANS), indirect=True)
def test_the_round_copies_the_frozen_plan_as_the_head_of_its_monitoring_child(
    planned, recurring_api, admin_conn_factory
):
    value = recurring_api
    _, _, first, snapshot = accepted_parent(value, "ACTIVE")
    plan = snapshot["payload"]["round_plan"]
    assert plan["action_kind"] == planned
    report = default_worker(value, admin_conn_factory)()
    env = value["env"]
    round_value = _one(env, "SELECT * FROM agent_responsibility_rounds")
    child = _one(env, "SELECT * FROM manager_cases")
    key = child["source_ref"]
    assert child["case_id"] == round_value["case_id"], report
    assert child["lifecycle"] == "monitoring" and child["version"] == 2
    if planned == "recheck":
        # PLAN68 D2: the reviewed created_at -> next_check_at gap moves to the round time.
        gap = datetime.fromisoformat(plan["next_check_at"]) - datetime.fromisoformat(
            plan["created_at"]
        )
        assert child["next_check_at"] == round_value["recorded_at"] + gap
    else:
        assert child["next_check_at"] == round_value["recorded_at"] + ROUND_FIRST_RECHECK_DELAY
    promise = _one(
        env,
        "SELECT * FROM agent_wakeup_commitments WHERE subject_kind='manager_case' "
        "AND subject_id=%s AND purpose='case_monitoring_recheck' AND status='active'",
        child["case_id"],
    )
    assert promise["due_at"] == child["next_check_at"]
    decision = _one(
        env,
        "SELECT * FROM agent_action_decisions WHERE subject_kind='case' AND subject_id=%s",
        child["case_id"],
    )
    payload = decision["payload"]
    assert decision["round_handoff_ref"] == round_value["round_id"]
    assert payload["round_handoff_ref"] == str(round_value["round_id"])
    assert payload["subject_version"] == child["version"]
    assert payload["supersedes_decision_id"] == str(snapshot["initial_decision_id"])
    assert payload["created_at"] == round_value["recorded_at"].isoformat()
    assert payload["next_check_at"] == (
        child["next_check_at"].isoformat() if planned == "recheck" else None
    )
    assert payload["wait_condition_ref"] == (f"{key}:wait" if planned == "wait" else None)
    assert payload["arguments_ref"] == (f"{key}:arguments" if planned == "compute" else None)
    assert payload["expected_result_ref"] == f"{key}:result"
    # 🔒 The copy keeps the reviewed plan's policy, runtime pins, action and tool binding.
    assert _without(payload) == _without(snapshot["payload"]["round_plan"])
    assert decision["producer_handoff_ref"] is None
    assert decision["responsibility_handoff_ref"] is None
    refs = [item["evidence_ref"] for item in payload["basis"]]
    assert refs == [
        f"manager-case:{child['case_id']}",
        f"manager-accepted-responsibility:{snapshot['snapshot_id']}",
        f"manager-responsibility-round:{round_value['round_id']}",
    ]
    head = _one(
        env,
        "SELECT * FROM agent_action_heads WHERE subject_kind='case' AND subject_id=%s",
        child["case_id"],
    )
    assert head["decision_id"] == decision["decision_id"] and head["head_version"] == 1
    assert _claim(env, first["commitment_id"])["status"] == "done"
    assert value["gateway"].stages == ["interpret", "plan"]


def test_a_review_accepted_before_0173_goes_to_a_person_without_a_child(
    recurring_api, admin_conn_factory, monkeypatch
):
    value = recurring_api
    _, _, first, _ = accepted_parent(value, "ACTIVE")
    decode = round_store.decode_parent_snapshot

    def accepted_before_0173(raw):
        return replace(decode(raw), round_plan=None, business_date=None)

    monkeypatch.setattr(round_store, "decode_parent_snapshot", accepted_before_0173)
    report = default_worker(value, admin_conn_factory)()
    env = value["env"]
    claim = _claim(env, first["commitment_id"])
    assert (claim["status"], claim["error_code"]) == ("attention", "round_plan_unavailable"), report
    assert _count(env, "manager_cases") == 0
    assert _count(env, "agent_responsibility_rounds") == 0
    assert env["admin"].execute(ACTIVE_PARENT_WAKEUPS).fetchall() == [first]


@pytest.mark.parametrize(
    ("drift", "reason"),
    [
        pytest.param(
            lambda current, binding: (current, replace(binding, runtime_artifact_ref="art:x")),
            "round_runtime_changed",
            id="runtime",
        ),
        pytest.param(
            lambda current, binding: (
                replace(current, delegation_policy_hash="0" * 64),
                binding,
            ),
            "round_policy_changed",
            id="policy",
        ),
    ],
)
def test_a_changed_policy_or_runtime_goes_to_a_person_without_a_child(
    recurring_api, admin_conn_factory, monkeypatch, drift, reason
):
    value = recurring_api
    _, _, first, _ = accepted_parent(value, "ACTIVE")
    review = PostgresManagerDecisionRepository.review_binding

    def drifted(self, *args, **kwargs):
        return drift(*review(self, *args, **kwargs))

    monkeypatch.setattr(PostgresManagerDecisionRepository, "review_binding", drifted)
    report = default_worker(value, admin_conn_factory)()
    env = value["env"]
    claim = _claim(env, first["commitment_id"])
    assert (claim["status"], claim["error_code"]) == ("attention", reason), report
    assert _count(env, "manager_cases") == 0
    assert _count(env, "agent_responsibility_rounds") == 0
    assert env["admin"].execute(ACTIVE_PARENT_WAKEUPS).fetchall() == [first]


def _sign_append(repository, cur, payload, event):
    """Sign a round head directly, skipping every Python check, so only the DB decides."""
    digest = sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    stored = repository._events.append_in_transaction(cur, replace(event, payload_hash=digest))
    return repository._commit(
        cur,
        "append",
        {
            "payload": payload,
            "payload_hash": digest,
            "event_id": stored.event_id,
            "retention_policy_ref": repository._retention_policy,
            "retention_seconds": repository._retention_seconds,
        },
    )


@pytest.mark.parametrize(
    "tamper",
    [
        pytest.param(lambda p: {**p, "reason_code": "tampered"}, id="other-plan-field"),
        pytest.param(lambda p: {**p, "subject_version": 1}, id="stale-child-version"),
        pytest.param(
            lambda p: {**p, "next_check_at": p["created_at"]}, id="next-check-on-non-recheck"
        ),
        pytest.param(lambda p: {**p, "round_handoff_ref": str(uuid4())}, id="absent-round"),
        pytest.param(lambda p: {**p, "supersedes_decision_id": str(uuid4())}, id="other-original"),
        pytest.param(lambda p: {**p, "expected_result_ref": "elsewhere"}, id="other-result-ref"),
    ],
)
def test_the_db_refuses_a_signed_round_head_that_is_not_the_frozen_plan_copy(
    recurring_api, admin_conn_factory, monkeypatch, tamper
):
    value = recurring_api
    _, _, first, _ = accepted_parent(value, "ACTIVE")
    append = PostgresManagerDecisionRepository.append_in_transaction
    raised: list[Exception] = []

    def tampered(self, cur, decision, *, actor, event):
        if not isinstance(decision, ManagerResponsibilityRoundDecision):
            return append(self, cur, decision, actor=actor, event=event)
        try:
            return _sign_append(self, cur, tamper(decision_payload(decision)), event)
        except Exception as exc:
            raised.append(exc)
            raise

    monkeypatch.setattr(PostgresManagerDecisionRepository, "append_in_transaction", tampered)
    report = default_worker(value, admin_conn_factory)()
    env = value["env"]
    assert [type(exc) for exc in raised] == [ForeignKeyViolation], report
    assert "round head requires" in str(raised[0])
    assert _count(env, "manager_cases") == 0
    assert _count(env, "agent_responsibility_rounds") == 0
    assert env["admin"].execute(ACTIVE_PARENT_WAKEUPS).fetchall() == [first]


@pytest.mark.parametrize(
    ("blank", "error"),
    [
        pytest.param(lambda p: {**p, "round_handoff_ref": ""}, CheckViolation, id="round"),
        pytest.param(
            lambda p: {**_without(p, ("round_handoff_ref",)), "responsibility_handoff_ref": ""},
            CheckViolation,
            id="responsibility",
        ),
        # 0140's own trigger casts this key without NULLIF, so it never reached a bypass.
        pytest.param(
            lambda p: {**_without(p, ("round_handoff_ref",)), "producer_handoff_ref": ""},
            InvalidTextRepresentation,
            id="producer",
        ),
    ],
)
def test_the_db_refuses_a_blank_handoff_that_would_skip_the_binding_checks(
    recurring_api, admin_conn_factory, monkeypatch, blank, error
):
    """A blank handoff string is neither NULL (the binding trigger's WHEN) nor a uuid (the
    handoff triggers' NULLIF and the FK), so without a CHECK no binding check would see it."""
    value = recurring_api
    _, _, first, _ = accepted_parent(value, "ACTIVE")
    append = PostgresManagerDecisionRepository.append_in_transaction
    raised: list[Exception] = []

    def blanked(self, cur, decision, *, actor, event):
        if not isinstance(decision, ManagerResponsibilityRoundDecision):
            return append(self, cur, decision, actor=actor, event=event)
        try:
            return _sign_append(self, cur, blank(decision_payload(decision)), event)
        except Exception as exc:
            raised.append(exc)
            raise

    monkeypatch.setattr(PostgresManagerDecisionRepository, "append_in_transaction", blanked)
    report = default_worker(value, admin_conn_factory)()
    env = value["env"]
    assert [type(exc) for exc in raised] == [error], report
    if error is CheckViolation:
        assert raised[0].diag.constraint_name == "decision_handoff_not_blank"
    assert _count(env, "manager_cases") == 0
    assert _count(env, "agent_action_decisions", "WHERE subject_kind='case'") == 0
    assert env["admin"].execute(ACTIVE_PARENT_WAKEUPS).fetchall() == [first]


@pytest.mark.parametrize(
    "shape",
    [
        pytest.param({"round_handoff_ref": None}, id="null-round"),
        pytest.param({"responsibility_handoff_ref": None}, id="null-responsibility"),
        pytest.param({"producer_handoff_ref": None}, id="null-producer"),
    ],
)
def test_a_present_handoff_key_must_be_a_nonblank_string(recurring_api, admin_conn_factory, shape):
    """The CHECK alone, with triggers and FKs off for one rolled-back insert.

    A JSON null handoff is checked as a plain decision, then decodes as the handoff subtype
    because _decode picks it by the key, so the stored row could never be read back. Any other
    non-uuid value already fails the generated column's uuid cast.
    """
    value = recurring_api
    accepted_parent(value, "ACTIVE")
    default_worker(value, admin_conn_factory)()
    env = value["env"]
    admin = env["admin"]
    decision = _one(env, "SELECT * FROM agent_action_decisions WHERE subject_kind='case'")
    columns = {
        row["column_name"]: row["data_type"]
        for row in admin.execute(
            "SELECT column_name,data_type FROM information_schema.columns "
            "WHERE table_name='agent_action_decisions' AND is_generated='NEVER' "
            "ORDER BY ordinal_position"
        ).fetchall()
    }
    decision_id = str(uuid4())
    payload = {**_without(decision["payload"], ("round_handoff_ref",)), **shape}
    copy = {
        **{name: decision[name] for name in columns},
        "decision_id": decision_id,
        "decision_version": 99,
        "payload": {**payload, "decision_id": decision_id, "decision_version": 99},
    }
    values = [Jsonb(v) if columns[k] == "jsonb" else v for k, v in copy.items()]
    with pytest.raises(CheckViolation) as raised:
        with admin.transaction():
            admin.execute("SET LOCAL session_replication_role=replica")
            admin.execute(
                f"INSERT INTO agent_action_decisions({','.join(copy)}) "
                f"VALUES ({','.join(['%s'] * len(copy))})",
                values,
            )
    assert raised.value.diag.constraint_name == "decision_handoff_not_blank"
    assert _count(env, "agent_action_decisions", "WHERE subject_kind='case'") == 1


def test_one_round_has_one_copied_head_decision(recurring_api, admin_conn_factory, monkeypatch):
    value = recurring_api
    _, _, first, _ = accepted_parent(value, "ACTIVE")
    select = PostgresManagerDecisionRepository.select_in_transaction
    raised: list[Exception] = []

    def select_then_copy_again(self, cur, decision, **kwargs):
        selected = select(self, cur, decision, **kwargs)
        if isinstance(decision, ManagerResponsibilityRoundDecision):
            again = replace(decision, decision_id=str(uuid4()), decision_version=2)
            event = kwargs["event"]
            audit = replace(
                event,
                event_id=str(uuid4()),
                source_event_id=f"{again.decision_id}:append",
                aggregate_ref=f"decision:{again.decision_id}",
                aggregate_version=2,
                payload_ref=f"decision:{again.decision_id}",
            )
            try:
                _sign_append(self, cur, decision_payload(again), audit)
            except Exception as exc:
                raised.append(exc)
                raise
        return selected

    monkeypatch.setattr(
        PostgresManagerDecisionRepository, "select_in_transaction", select_then_copy_again
    )
    report = default_worker(value, admin_conn_factory)()
    env = value["env"]
    assert [type(exc) for exc in raised] == [ForeignKeyViolation], report
    assert "round head requires" in str(raised[0])
    assert _count(env, "manager_cases") == 0
    assert env["admin"].execute(ACTIVE_PARENT_WAKEUPS).fetchall() == [first]


def test_raw_app_sql_cannot_write_a_round_head(recurring_api, admin_conn_factory):
    value = recurring_api
    accepted_parent(value, "ACTIVE")
    default_worker(value, admin_conn_factory)()
    env = value["env"]
    decision = _one(env, "SELECT * FROM agent_action_decisions WHERE subject_kind='case'")
    access = PostgresManagerRepositoryAccess(env["app"])
    scope = ManagerWorkScope(env["access"].tenant_id, str(decision["store_id"]))
    actor = access.resolve_human(value["owner"], scope=scope)
    copy = {**decision["payload"], "decision_id": str(uuid4()), "decision_version": 2}
    with pytest.raises(InsufficientPrivilege):
        with access.session(scope, actor) as cur:
            cur.execute(
                "INSERT INTO agent_action_decisions(tenant_id,decision_id,subject_kind,subject_id,"
                "decision_version,payload) VALUES (%s,%s,'case',%s,2,%s::jsonb)",
                (
                    scope.tenant_id,
                    copy["decision_id"],
                    decision["subject_id"],
                    json.dumps(copy),
                ),
            )
    assert env["admin"].execute(
        "SELECT decision_id FROM agent_action_decisions WHERE subject_kind='case'"
    ).fetchall() == [{"decision_id": decision["decision_id"]}]


def test_a_child_cannot_enter_monitoring_without_its_recheck_promise(
    recurring_api, admin_conn_factory, monkeypatch
):
    """0151's deferred ledger check rolls the whole round back when the promise is missing."""
    value = recurring_api
    _, _, first, _ = accepted_parent(value, "ACTIVE")
    opened = round_store.PostgresResponsibilityRounds.open_round
    raised: list[Exception] = []

    def capture(self, context):
        try:
            return opened(self, context)
        except Exception as exc:
            raised.append(exc)
            raise

    monkeypatch.setattr(
        PostgresWakeupLedger, "schedule_case_monitoring_in_transaction", lambda *a, **k: None
    )
    monkeypatch.setattr(round_store.PostgresResponsibilityRounds, "open_round", capture)
    report = default_worker(value, admin_conn_factory)()
    env = value["env"]
    assert [type(exc) for exc in raised] == [CheckViolation], report
    assert "must match the active wakeup commitment" in str(raised[0])
    assert _count(env, "manager_cases") == 0
    assert _count(env, "agent_responsibility_rounds") == 0
    assert env["admin"].execute(ACTIVE_PARENT_WAKEUPS).fetchall() == [first]
