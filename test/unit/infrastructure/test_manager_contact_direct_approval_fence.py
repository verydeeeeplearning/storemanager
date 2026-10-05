"""Interim contact barrier at actual adapters; stateful cursor, no DB or effects."""

import copy
import hashlib
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from src.domain.entities.core import Actor
from src.domain.value_objects.enums import Role
from src.infrastructure.kernel.approval_reader import (
    ApprovalNotFound,
    ApprovalStateConflict,
    PostgresApprovalProcessor,
)
from src.infrastructure.outbox.worker import ApprovalNotApproved, OutboxService
from test.unit.domain.test_manager_contact_preview import prepare, uid


def actor(*, tenant=None, role=Role.TENANT, actor_id=None):
    return Actor(id=actor_id or uid(50), tenant_id=tenant or uid(1), role=role)


def scope():
    return SimpleNamespace(tenant_id=uid(1), apply=lambda conn: None)


def legacy_approval():
    return {
        "id": uid(40),
        "status": "pending",
        "requester_actor_id": uid(12),
        "required_role": "tenant",
        "run_id": uid(30),
        "store_id": uid(2),
        "preview_hash": "a" * 64,
        "preview_ref": "legacy:review",
        "payload_ref": "test:legacy-source",
        "payload_hash": hashlib.sha256(b"test:legacy-source").hexdigest(),
        "outbox_job_type": "capability_act",
        "outbox_idempotency_key": "legacy-effect-once",
        "action_risk_tier": "T2",
        "execute_before": None,
        "execution_expired": False,
        "aggregate_steps": None,
        "aggregate_payload_hash": None,
        "action_preview": "Legacy reviewed action",
        "manager_contact_preview": None,
        "manager_contact_semantic_hash": None,
    }


CONTACT_MARKERS = [
    pytest.param(
        {
            key: value
            for key, value in prepare().stager_fields().items()
            if key in {"manager_contact_preview", "manager_contact_semantic_hash", "preview_ref"}
        },
        id="canonical-typed",
    ),
    pytest.param({"manager_contact_preview": {}}, id="partial-empty-payload"),
    pytest.param({"manager_contact_preview": False}, id="forged-false-payload"),
    pytest.param({"manager_contact_preview": ""}, id="forged-empty-payload"),
    pytest.param({"manager_contact_semantic_hash": ""}, id="partial-empty-hash"),
    pytest.param({"manager_contact_semantic_hash": False}, id="forged-false-hash"),
    pytest.param({"manager_contact_semantic_hash": "f" * 64}, id="partial-hash"),
    pytest.param({"preview_ref": "manager-contact:"}, id="reserved-prefix"),
    pytest.param({"preview_ref": "manager-contact:v999:forged"}, id="reserved-unknown-version"),
]


class ApprovalDatabase:
    """Model pending/terminal CAS, unique receipt and transaction rollback."""

    def __init__(self, row=None):
        self.row = copy.deepcopy(row)
        self.run = {"status": "waiting_approval", "store_id": uid(2)}
        self.outbox = None
        self.events = []
        self.result = None
        self.rowcount = 0
        self.in_transaction = False

    def connect(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    @contextmanager
    def transaction(self):
        before = copy.deepcopy((self.row, self.run, self.outbox))
        self.in_transaction = True
        try:
            yield
        except Exception:
            self.row, self.run, self.outbox = before
            raise
        finally:
            self.in_transaction = False

    def cursor(self, **_):
        assert self.in_transaction
        return self

    def execute(self, sql, params=None):
        assert self.in_transaction
        self.events.append((sql, params))
        self.result = None
        self.rowcount = 0
        if sql.startswith("SELECT") and "FROM approval_requests" in sql:
            if params[0] == uid(40):
                self.result = copy.deepcopy(self.row)
        elif sql.startswith("SELECT") and "FROM graph_runs" in sql:
            self.result = copy.deepcopy(self.run)
        elif sql.startswith("UPDATE approval_requests"):
            if self.row is not None and self.row["status"] == "pending":
                if "status='approved'" in sql:
                    if self.row["required_role"] == params[2] and params[1] == uid(40):
                        self.row["status"] = "approved"
                        self.result = {"id": uid(40)}
                        self.rowcount = 1
                else:
                    self.row["status"] = "expired" if "status='expired'" in sql else params[0]
                    self.rowcount = 1
        elif sql.startswith("UPDATE graph_runs"):
            self.run["status"] = params[0] if "status=%s" in sql.replace(" ", "") else "timed_out"
            self.rowcount = 1
        elif sql.startswith("INSERT INTO graph_checkpoints"):
            self.rowcount = 1
        elif sql.startswith("INSERT INTO outbox"):
            if self.outbox is None:
                self.outbox = {
                    "id": uid(60),
                    "idempotency_key": params[2],
                    "job_type": params[3],
                    "payload_ref": params[4],
                    "aggregate_payload_hash": params[5] if len(params) > 5 else None,
                    "execute_before": params[6] if len(params) > 6 else None,
                }
                self.result = copy.deepcopy(self.outbox)
                self.rowcount = 1
        elif sql.startswith("SELECT") and "FROM outbox" in sql:
            self.result = copy.deepcopy(self.outbox)
        else:
            raise AssertionError("Unexpected cursor operation")

    def fetchone(self):
        return self.result


def assert_no_writes(db):
    assert not any(sql.startswith(("UPDATE", "INSERT", "DELETE")) for sql, _ in db.events)
    assert not any("FROM graph_runs" in sql for sql, _ in db.events)
    assert not any("agent_cases" in sql for sql, _ in db.events)


def enqueue(db, **kwargs):
    values = {
        "approval_request_id": uid(40),
        "approver": actor(),
        "job_type": "capability_act",
        "payload_ref": "test:legacy-source",
        "idempotency_key": "legacy-effect-once",
        "scope": scope(),
    }
    return OutboxService(db.connect).approve_and_enqueue(**{**values, **kwargs})


@pytest.mark.parametrize("marker", CONTACT_MARKERS)
@pytest.mark.parametrize("generic_guard", [False, True], ids=["no-guard", "noop-guard"])
def test_processor_cannot_activate_contact_with_absent_or_generic_guard(marker, generic_guard):
    db = ApprovalDatabase({**legacy_approval(), **marker})
    calls = []
    guard = (lambda *args: calls.append(args)) if generic_guard else None
    with pytest.raises(ApprovalStateConflict, match="manager contact"):
        PostgresApprovalProcessor(db.connect).approve(
            uid(40), scope(), approver=actor(), approval_guard=guard
        )
    assert calls == []
    assert db.row["status"] == "pending" and db.run["status"] == "waiting_approval"
    assert db.outbox is None
    assert_no_writes(db)


@pytest.mark.parametrize("marker", CONTACT_MARKERS)
@pytest.mark.parametrize("status", ["pending", "approved"])
def test_outbox_contact_marker_blocks_before_update_or_enqueue_on_locked_row(marker, status):
    db = ApprovalDatabase({**legacy_approval(), **marker, "status": status})
    with pytest.raises(ApprovalNotApproved, match="manager contact"):
        enqueue(db)
    assert db.row["status"] == status and db.outbox is None
    assert_no_writes(db)
    assert len(db.events) == 1
    assert "FROM approval_requests" in db.events[0][0] and "FOR UPDATE" in db.events[0][0]


def test_already_approved_contact_with_existing_receipt_cannot_reenqueue_changed_effect():
    db = ApprovalDatabase(
        {**legacy_approval(), "preview_ref": "manager-contact:", "status": "approved"}
    )
    db.outbox = {"id": uid(60)}
    with pytest.raises(ApprovalNotApproved):
        enqueue(db, payload_ref="test:changed-effect", idempotency_key="changed-effect")
    assert db.outbox == {"id": uid(60)}
    assert_no_writes(db)


@pytest.mark.parametrize("marker", CONTACT_MARKERS)
def test_processor_contact_reject_preserves_terminal_transition_without_new_effect(marker):
    db = ApprovalDatabase({**legacy_approval(), **marker})
    calls = []
    PostgresApprovalProcessor(db.connect).reject(
        uid(40),
        scope(),
        approver=actor(),
        expected_preview_hash="a" * 64,
        approval_guard=lambda cur, row: calls.append((cur, row["status"])),
    )
    assert calls == [(db, "pending")]
    assert db.row["status"] == "rejected" and db.run["status"] == "approval_rejected"
    assert db.outbox is None


@pytest.mark.parametrize(
    "decision,expected_run", [("approve", "resuming"), ("reject", "approval_rejected")]
)
def test_processor_legacy_decision_keeps_generic_guard_and_atomic_state(decision, expected_run):
    db = ApprovalDatabase(legacy_approval())
    calls = []
    getattr(PostgresApprovalProcessor(db.connect), decision)(
        uid(40),
        scope(),
        approver=actor(),
        expected_preview_hash="a" * 64,
        approval_guard=lambda cur, row: calls.append((cur, row["status"])),
    )
    assert calls == [(db, "pending")]
    assert db.row["status"] == ("approved" if decision == "approve" else "rejected")
    assert db.run["status"] == expected_run
    assert (db.outbox is not None) == (decision == "approve")


def test_outbox_legacy_approve_and_exact_replay_return_one_receipt():
    db = ApprovalDatabase(legacy_approval())
    first = enqueue(db)
    receipt = copy.deepcopy(db.outbox)
    assert first == uid(60) and db.row["status"] == "approved"
    assert enqueue(db) == first and db.outbox == receipt


@pytest.mark.parametrize("status", ["rejected", "expired", "cancelled"])
def test_outbox_legacy_terminal_nonapproval_cannot_create_effect(status):
    db = ApprovalDatabase({**legacy_approval(), "status": status})
    with pytest.raises(ApprovalNotApproved):
        enqueue(db)
    assert db.row["status"] == status and db.outbox is None


@pytest.mark.parametrize("decision", ["approve", "reject"])
@pytest.mark.parametrize("invalid", ["hash", "self", "tenant", "role"])
def test_processor_legacy_and_contact_reject_keep_existing_actor_and_hash_fences(decision, invalid):
    db = ApprovalDatabase(legacy_approval())
    if decision == "reject":
        db.row["preview_ref"] = "manager-contact:"
    reviewer = actor()
    expected = "a" * 64
    if invalid == "hash":
        expected = "b" * 64
    elif invalid == "self":
        reviewer = actor(actor_id=uid(12))
    elif invalid == "tenant":
        reviewer = actor(tenant=uid(90))
    else:
        reviewer = actor(role=Role.STORE_MGR)
    with pytest.raises((ApprovalStateConflict, PermissionError)):
        getattr(PostgresApprovalProcessor(db.connect), decision)(
            uid(40), scope(), approver=reviewer, expected_preview_hash=expected
        )
    assert db.row["status"] == "pending" and db.outbox is None
    assert_no_writes(db)


def test_processor_missing_approval_still_returns_not_found():
    db = ApprovalDatabase()
    with pytest.raises(ApprovalNotFound):
        PostgresApprovalProcessor(db.connect).approve(uid(40), scope(), approver=actor())
    assert_no_writes(db)


def test_outbox_missing_approval_cannot_enqueue():
    db = ApprovalDatabase()
    with pytest.raises(ApprovalNotApproved):
        enqueue(db)
    assert db.outbox is None
    assert_no_writes(db)


def test_missing_row_cannot_be_replaced_by_unchecked_contact_between_read_and_update():
    class ConcurrentInsertAfterMissingRead(ApprovalDatabase):
        def execute(self, sql, params=None):
            if sql.startswith("UPDATE approval_requests") and self.row is None:
                # A missing FOR UPDATE row holds no row lock. Model a new committed
                # contact before the next statement, without pretending to test PG.
                self.row = {**legacy_approval(), "preview_ref": "manager-contact:"}
            super().execute(sql, params)

    db = ConcurrentInsertAfterMissingRead()
    with pytest.raises(ApprovalNotApproved):
        enqueue(db)
    assert db.row is None and db.outbox is None
    assert_no_writes(db)


@pytest.mark.parametrize("reviewer", [actor(tenant=uid(90)), actor(role=Role.STORE_MGR)])
def test_outbox_existing_tenant_and_role_fences_precede_row_access(reviewer):
    db = ApprovalDatabase(legacy_approval())
    with pytest.raises(ApprovalNotApproved):
        enqueue(db, approver=reviewer)
    assert db.events == [] and db.row["status"] == "pending" and db.outbox is None


def test_processor_legacy_expired_approval_keeps_timeout_without_effect():
    db = ApprovalDatabase({**legacy_approval(), "execution_expired": True})
    with pytest.raises(ApprovalStateConflict, match="deadline expired"):
        PostgresApprovalProcessor(db.connect).approve(uid(40), scope(), approver=actor())
    assert db.row["status"] == "expired" and db.run["status"] == "timed_out"
    assert db.outbox is None
