"""RUN-02: canonical approval, frozen outbox binding, live lease and strict nonce dedupe."""

import hashlib
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.kernel.run_state_store import (
    PostgresResumeNonceConsumer,
    PostgresRunStateStore,
    ResumeAlreadyConsumed,
)

_SCOPE = SimpleNamespace(tenant_id="tenant-1", apply=lambda _: None)
_CLAIM = ClaimedRun("run-1", 3, "resuming", "worker-1")
_APPROVAL = {
    "id": "approval-1",
    "tenant_id": "tenant-1",
    "run_id": "run-1",
    "store_id": "store-1",
    "idempotency_key": "approve:run-1",
    "status": "approved",
    "decided_at": "now",
    "decided_by": "human-1",
    "payload_ref": "payload://frozen",
    "payload_hash": hashlib.sha256(b"payload://frozen").hexdigest(),
    "preview_hash": "a" * 64,
    "preview_ref": "preview://frozen",
    "action_hash": "b" * 64,
    "outbox_job_type": "capability_act",
    "outbox_idempotency_key": "act:run-1",
    "aggregate_payload_hash": None,
    "aggregate_steps": None,
    "execute_before": None,
}
_RUN = {
    "tenant_id": "tenant-1",
    "run_id": "run-1",
    "store_id": "store-1",
    "status": "resuming",
    "run_version": 3,
    "lease_owner": "worker-1",
    "lease_valid": True,
    "stop_requested_at": None,
}
_OUTBOX = {
    "id": "job-1",
    "tenant_id": "tenant-1",
    "approval_request_id": "approval-1",
    "payload_ref": "payload://frozen",
    "job_type": "capability_act",
    "idempotency_key": "act:run-1",
    "aggregate_payload_hash": None,
    "execute_before": None,
}


def _adapter(approval=None, run=None, outbox=None):
    module = import_module("src.infrastructure.kernel.approval_resume")
    cursor = MagicMock()
    rows = [
        dict(_APPROVAL if approval is None else approval),
        dict(_RUN if run is None else run),
        dict(_OUTBOX if outbox is None else outbox),
    ]
    cursor.fetchone.side_effect = lambda: rows[(cursor.fetchone.call_count - 1) % 3]
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value = cursor
    return module.PostgresApprovalResumeAcknowledger(lambda: conn), cursor, conn, rows


def test_prepare_is_read_only_and_pins_canonical_approval_outbox():
    adapter, cursor, conn, _ = _adapter()
    binding = adapter.prepare(_CLAIM, _SCOPE)
    assert binding.approval_request_id == "approval-1"
    assert binding.outbox_id == "job-1" and binding.decision == "yes"
    assert not conn.execute.called
    assert all(call.args[0].startswith("SELECT") for call in cursor.execute.call_args_list)
    assert "approve:run-1" in cursor.execute.call_args_list[0].args[1]


@pytest.mark.parametrize(
    "field,value",
    [
        ("run_version", 2),
        ("lease_owner", "other-worker"),
        ("lease_valid", False),
        ("tenant_id", "other-tenant"),
        ("run_id", "other-run"),
        ("stop_requested_at", "now"),
        ("status", "completed"),
        ("store_id", "other-store"),
    ],
)
def test_prepare_rejects_stale_or_foreign_run_fence(field, value):
    adapter, _, conn, _ = _adapter(run={**_RUN, field: value})
    with pytest.raises(InvalidValue):
        adapter.prepare(_CLAIM, _SCOPE)
    assert not conn.execute.called


@pytest.mark.parametrize(
    "part,field,value",
    [
        ("approval", "idempotency_key", "other-key"),
        ("approval", "tenant_id", "other-tenant"),
        ("approval", "run_id", "other-run"),
        ("approval", "payload_hash", "wrong"),
        ("approval", "decided_by", None),
        ("outbox", "payload_ref", "payload://changed"),
        ("outbox", "approval_request_id", "other-approval"),
        ("outbox", "tenant_id", "other-tenant"),
        ("outbox", "idempotency_key", "other-key"),
    ],
)
def test_prepare_rejects_unbound_approval_or_outbox(part, field, value):
    original = _APPROVAL if part == "approval" else _OUTBOX
    adapter, _, conn, _ = _adapter(**{part: {**original, field: value}})
    with pytest.raises(InvalidValue):
        adapter.prepare(_CLAIM, _SCOPE)
    assert not conn.execute.called


def test_ack_rejects_binding_that_drifted_after_prepare():
    adapter, _, conn, rows = _adapter()
    binding = adapter.prepare(_CLAIM, _SCOPE)
    rows[0]["preview_hash"] = "c" * 64
    with pytest.raises(InvalidValue):
        adapter.acknowledge(_CLAIM, _SCOPE, binding)
    assert not conn.execute.called


def test_nonce_consumer_does_not_treat_arbitrary_unique_conflict_as_success():
    store = MagicMock()
    store.consume_resume_nonce.side_effect = ResumeAlreadyConsumed()
    store.resume_nonce_matches.return_value = False
    consumer = PostgresResumeNonceConsumer(store)
    with pytest.raises(InvalidValue):
        consumer("run-1", "approval-1", _SCOPE)


def test_nonce_consumer_accepts_only_a_verified_identical_duplicate():
    store = MagicMock()
    store.consume_resume_nonce.side_effect = ResumeAlreadyConsumed()
    store.resume_nonce_matches.return_value = True
    assert PostgresResumeNonceConsumer(store)("run-1", "approval-1", _SCOPE) is False
    store.resume_nonce_matches.assert_called_once()


def test_ack_uses_the_existing_consumer_inside_the_locked_transaction():
    adapter, _, conn, _ = _adapter()
    adapter._consume = MagicMock(return_value=True)
    binding = adapter.prepare(_CLAIM, _SCOPE)
    adapter.acknowledge(_CLAIM, _SCOPE, binding)
    adapter._consume.assert_called_once_with("run-1", "approval-1", _SCOPE, connection=conn)


def test_pending_approval_is_waiting_and_rejection_has_no_ack_or_outbox():
    adapter, cursor, _, _ = _adapter()
    cursor.fetchone.side_effect = [{**_APPROVAL, "status": "pending"}, _RUN]
    assert adapter.prepare(_CLAIM, _SCOPE) is None
    cursor.fetchone.side_effect = [{**_APPROVAL, "status": "rejected"}, _RUN, None]
    rejected = adapter.prepare(_CLAIM, _SCOPE)
    assert rejected.decision == "no" and rejected.outbox_id is None
    adapter._consume = MagicMock()
    with pytest.raises(InvalidValue):
        adapter.acknowledge(_CLAIM, _SCOPE, rejected)
    adapter._consume.assert_not_called()


@pytest.mark.parametrize("approval,outbox", [(None, None), (_APPROVAL, None)])
def test_resuming_cannot_lose_approval_or_approved_outbox(approval, outbox):
    adapter, cursor, _, _ = _adapter()
    cursor.fetchone.side_effect = [approval, _RUN, outbox]
    with pytest.raises(InvalidValue):
        adapter.prepare(_CLAIM, _SCOPE)


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"tenant_id": "other-tenant"},
        {"run_id": "other-run"},
        {"approval_request_id": "other-approval"},
        {"resume_nonce": "other-nonce"},
        {"consumed_at": None},
    ],
)
def test_duplicate_storage_check_requires_every_binding_and_consumed_timestamp(change):
    cursor = MagicMock()
    cursor.fetchall.return_value = [
        {
            "tenant_id": "tenant-1",
            "run_id": "run-1",
            "approval_request_id": "approval-1",
            "resume_nonce": "run-1:resume",
            "consumed_at": "now",
            **change,
        }
    ]
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value = cursor
    result = PostgresRunStateStore(lambda: conn).resume_nonce_matches(
        "run-1", "approval-1", "run-1:resume", _SCOPE
    )
    assert result is (not change)
