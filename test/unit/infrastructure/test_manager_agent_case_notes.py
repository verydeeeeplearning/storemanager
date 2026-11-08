"""Private questions lose readability when the actual head or current owner changes."""

from contextlib import nullcontext
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_agent_followup import hold_manager_agent_case
from src.domain.entities.manager_case import transition_manager_case
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle, NextActionKind
from src.infrastructure.persistence.manager_agent_case_notes import PostgresManagerAgentCaseNotes
from src.infrastructure.persistence.manager_case_repository import _action_json
from test.unit.domain.test_manager_agent_operational_input import NOW, source


class Cursor:
    def __init__(self, reader):
        self.reader = reader
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=()):
        if "clock_timestamp() AS now" in sql:
            self.rows = [{"now": self.reader.now}]
        elif "n.body" in sql:
            self.reader.order.append("body")
            self.rows = [self.reader.row]
        elif "c.next_user_action->>'kind'" in sql:
            self.reader.order.append("metadata")
            wire = _action_json(self.reader.case.next_user_action)
            expected, purpose, case_id = params[5:8]
            self.rows = (
                [self.reader.row]
                if wire
                and wire.obj["kind"] == expected
                and self.reader.row["question_purpose"] == purpose
                and (case_id is None or self.reader.row["case_id"] == case_id)
                else []
            )
        else:
            self.reader.order.append("metadata")
            self.rows = [self.reader.row]
        return self

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class Connection:
    def __init__(self, reader):
        self.reader = reader

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def transaction(self):
        return nullcontext()

    def cursor(self, **kwargs):
        return Cursor(self.reader)


class Reader(PostgresManagerAgentCaseNotes):
    def __init__(self):
        operational = source()
        value = operational.current_case
        value = transition_manager_case(
            case=value,
            expected_tenant_id=value.tenant_id,
            expected_store_id=value.store_id,
            target=CaseLifecycle.ASSESSING,
            event_id=str(uuid4()),
            idempotency_key="assessment",
            actor_type="platform_service_account",
            actor_ref=str(uuid4()),
            occurred_at=NOW,
        ).case
        self.note_id = str(uuid4())
        result_ref = f"manager-agent-case-question:{self.note_id}"
        self.case = hold_manager_agent_case(
            case=value,
            tenant_id=value.tenant_id,
            store_id=value.store_id,
            event_id=str(uuid4()),
            idempotency_key="note-head",
            actor_ref=str(uuid4()),
            evidence_ref=result_ref,
            run_ref="manager-run:test",
            now=NOW,
            question=True,
        ).case
        self.access = ConversationAccess(
            value.tenant_id,
            operational.wakeup.acting_for_actor_id,
            frozenset({value.store_id}),
            role="owner",
        )
        self.row = dict(
            note_id=self.note_id,
            case_id=self.case.case_id,
            store_id=self.case.store_id,
            tenant_id=self.case.tenant_id,
            kind="question",
            question_purpose="facts",
            body="어느 지시를 먼저 적용할까요?",
            # Mirrors the 0230 column: this question asks which instruction wins.
            conflicting_instructions=True,
            owner_actor_id=self.access.actor_id,
            acting_for_actor_id=self.access.actor_id,
            acting_for_role=self.access.role,
            action="ask_owner",
            terminal=True,
            after_version=self.case.version,
            result_ref=result_ref,
            created_at=NOW,
            note_expires_at=NOW + timedelta(hours=1),
            receipt_expires_at=NOW + timedelta(hours=1),
        )
        self.now = NOW
        self.order = []
        self.after_lock = lambda: None
        self._connect = lambda: Connection(self)
        self._cases = SimpleNamespace(lock_in_transaction=self.lock)

    def lock(self, *args, **kwargs):
        self.order.append("case")
        self.after_lock()
        return self.case


@pytest.fixture
def reader(monkeypatch):
    item = Reader()
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_case_notes.GucTenantScope.apply",
        lambda *args: None,
    )

    def membership(cur, access, store_id):
        item.order.append("membership")
        if store_id not in access.authorized_store_ids:
            raise PermissionDenied("current store membership is unavailable")

    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_case_notes.require_store_in_scope", membership
    )
    return item


def test_current_question_returns_only_the_typed_product_note_after_current_checks(reader):
    note = reader.read_note(reader.note_id, reader.access, store_id=reader.case.store_id)
    assert note.kind == "question" and note.body == reader.row["body"]
    assert note.result_ref == reader.row["result_ref"]
    assert note.conflicting_instructions is True
    assert (
        reader.order.index("membership") < reader.order.index("case") < reader.order.index("body")
    )
    assert set(note.__dataclass_fields__) == {
        "note_id",
        "case_id",
        "store_id",
        "kind",
        "result_ref",
        "body",
        "created_at",
        "conflicting_instructions",
    }


@pytest.mark.parametrize("change", ["case_version", "owner", "role", "store", "reference"])
def test_a_changed_actual_binding_never_returns_a_private_body(reader, change):
    if change == "case_version":
        reader.case = replace(reader.case, version=reader.case.version + 1)
    elif change == "owner":
        reader.row["acting_for_actor_id"] = str(uuid4())
    elif change == "role":
        reader.row["acting_for_role"] = "hq_admin"
    elif change == "store":
        reader.row["store_id"] = str(uuid4())
    else:
        reader.row["result_ref"] = f"manager-agent-case-question:{uuid4()}"
    assert reader.read_note(reader.note_id, reader.access, store_id=reader.case.store_id) is None


@pytest.mark.parametrize("expiry", ["note_expires_at", "receipt_expires_at"])
def test_expiry_while_waiting_for_case_lock_hides_the_question(reader, expiry):
    reader.after_lock = lambda: setattr(reader, "now", NOW + timedelta(hours=1))
    reader.row[expiry] = NOW + timedelta(hours=1)
    assert reader.read_note(reader.note_id, reader.access, store_id=reader.case.store_id) is None


def test_revoked_store_membership_is_checked_before_note_lookup(reader):
    denied = replace(reader.access, authorized_store_ids=frozenset())
    with pytest.raises(PermissionDenied):
        reader.read_note(reader.note_id, denied, store_id=reader.case.store_id)
    assert "body" not in reader.order


def test_pending_questions_are_bounded_and_require_current_decision_head(reader):
    notes = reader.pending_questions(reader.access, store_id=reader.case.store_id)
    assert len(notes) == 1 and notes[0].note_id == reader.note_id
    reader.case = replace(reader.case, next_user_action=None)
    assert reader.pending_questions(reader.access, store_id=reader.case.store_id) == ()
    with pytest.raises(InvalidValue):
        reader.pending_questions(reader.access, store_id=reader.case.store_id, limit=101)


def test_pending_questions_keep_facts_and_feedback_queues_separate(reader):
    reader.row["question_purpose"] = "feedback"
    reader.case = replace(
        reader.case,
        next_user_action=replace(
            reader.case.next_user_action, kind=NextActionKind.PROVIDE_FEEDBACK
        ),
    )
    assert reader.pending_questions(reader.access, store_id=reader.case.store_id) == ()
    notes = reader.pending_questions(reader.access, store_id=reader.case.store_id, _feedback=True)
    assert len(notes) == 1 and notes[0].note_id == reader.note_id


def test_pending_questions_filter_the_requested_case_before_locking(reader):
    assert (
        reader.pending_questions(reader.access, store_id=reader.case.store_id, case_id=str(uuid4()))
        == ()
    )
    assert "case" not in reader.order
    notes = reader.pending_questions(
        reader.access, store_id=reader.case.store_id, case_id=reader.case.case_id
    )
    assert len(notes) == 1 and notes[0].note_id == reader.note_id


@pytest.mark.parametrize("change", ["case_version", "owner", "role", "store", "reference"])
def test_pending_question_never_returns_changed_current_binding(reader, change):
    if change == "case_version":
        reader.case = replace(reader.case, version=reader.case.version + 1)
    elif change == "owner":
        reader.row["acting_for_actor_id"] = str(uuid4())
    elif change == "role":
        reader.row["acting_for_role"] = "hq_admin"
    elif change == "store":
        reader.row["store_id"] = str(uuid4())
    else:
        reader.row["result_ref"] = f"manager-agent-case-question:{uuid4()}"
    assert reader.pending_questions(reader.access, store_id=reader.case.store_id) == ()


@pytest.mark.parametrize("expiry", ["note_expires_at", "receipt_expires_at"])
def test_pending_question_expiry_during_case_lock_hides_retained_candidate(reader, expiry):
    reader.after_lock = lambda: setattr(reader, "now", NOW + timedelta(hours=1))
    reader.row[expiry] = NOW + timedelta(hours=1)
    assert reader.pending_questions(reader.access, store_id=reader.case.store_id) == ()
