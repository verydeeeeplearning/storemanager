"""Q03: actual adapters reserve attention admission before returning a handover item.

No database is opened. Cursors return already-selected rows; these tests verify durable
write/CAS ordering, canonical clock use, and the actual default caller, not SQL fairness.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from src.domain.entities.wakeup_claim import WakeupClaim, WakeupClaimStatus
from src.domain.entities.wakeup_commitment import (
    CASE_MONITORING_RECHECK,
    WakeupSubjectKind,
    schedule_wakeup,
)
from src.infrastructure.persistence import wakeup_claim_repository as repository
from src.infrastructure.persistence.manager_case_repository import ManagerCaseConflict
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims

TENANT = "11111111-1111-4111-8111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
CASE = "33333333-3333-4333-8333-333333333333"
COMMITMENT = "44444444-4444-4444-8444-444444444444"
RUN = "55555555-5555-4555-8555-555555555555"
NOW = datetime(2026, 10, 5, 8, 0, tzinfo=UTC)


def _commitment():
    return schedule_wakeup(
        current=None,
        tenant_id=TENANT,
        commitment_id=COMMITMENT,
        subject_kind=WakeupSubjectKind.MANAGER_CASE,
        subject_id=CASE,
        store_id=STORE,
        purpose=CASE_MONITORING_RECHECK,
        due_at=NOW - timedelta(hours=1),
        recurrence_seconds=None,
        source_ref="case-event:attention-regression",
        reason_code="monitoring_resumed",
        created_by="existing-acceptor",
        now=NOW - timedelta(hours=2),
    ).commitment


def _attention():
    return WakeupClaim(
        TENANT,
        COMMITMENT,
        WakeupClaimStatus.ATTENTION,
        3,
        3,
        None,
        None,
        RUN,
        "run_ended_unapplied",
    )


class SelectedRowCursor:
    def __init__(self):
        self.queries = []

    def execute(self, query, params):
        self.queries.append((query, params))

    def fetchall(self):
        return [asdict(_commitment())]


def _adapter(monkeypatch):
    cur = SelectedRowCursor()
    claims = repository.PostgresWakeupClaims()
    prior = repository.StoredWakeupClaim(_attention(), 7)
    claims.get_in_transaction = Mock(return_value=prior)
    writes = []

    def write(cursor, claim, current, now):
        writes.append((cursor, claim, current, now))
        return repository.StoredWakeupClaim(claim, current.version + 1)

    claims._write = Mock(side_effect=write)
    monkeypatch.setattr(repository, "db_now", lambda cursor: NOW)
    return cur, claims, prior, writes


def _claim(claims, cur):
    return claims.claim_due_in_transaction(
        cur, TENANT, owner="existing-worker", lease_seconds=60, limit=1, max_attempts=3
    )


def test_existing_attention_is_saved_with_new_cas_version_before_return(monkeypatch):
    cur, claims, prior, writes = _adapter(monkeypatch)
    [due] = _claim(claims, cur)
    assert len(writes) == 1, "handover must not be returned with unchanged attention metadata"
    _, admitted, previous, clock = writes[0]
    assert previous == prior and clock == NOW
    assert due.stored.version == 8
    assert due.stored.claim == admitted
    assert (admitted.attention_attempts, admitted.attention_retry_at) == (
        1,
        NOW + timedelta(seconds=60),
    )
    assert (admitted.status, admitted.claim_generation, admitted.attempts, admitted.run_id) == (
        WakeupClaimStatus.ATTENTION,
        3,
        3,
        RUN,
    )


def test_attention_admission_cas_loss_prevents_any_handover_item(monkeypatch):
    cur, claims, _, _ = _adapter(monkeypatch)
    claims._write.side_effect = ManagerCaseConflict("concurrent admission")
    with pytest.raises(ManagerCaseConflict, match="concurrent admission"):
        _claim(claims, cur)


def test_admission_uses_fresh_post_lock_db_time_instead_of_selection_snapshot(monkeypatch):
    cur, claims, _, writes = _adapter(monkeypatch)
    admission_time = NOW + timedelta(seconds=10)
    clock = Mock(side_effect=[NOW, admission_time])
    monkeypatch.setattr(repository, "db_now", clock)
    [due] = _claim(claims, cur)
    assert len(writes) == 1, "the selected attention must spend an admission before handover"
    assert clock.call_count == 2
    assert writes[0][3] == admission_time
    assert due.stored.claim.attention_retry_at == admission_time + timedelta(seconds=60)


def test_clock_reversal_after_selection_does_not_admit_a_not_yet_due_retry(monkeypatch):
    policy_type = getattr(repository, "AttentionRecoveryPolicy", None)
    assert callable(policy_type), "selector and post-lock admission share the bounded policy"
    cur, claims, prior, writes = _adapter(monkeypatch)
    waiting = replace(prior.claim, attention_attempts=1, attention_retry_at=NOW)
    claims.get_in_transaction.return_value = repository.StoredWakeupClaim(waiting, 8)
    monkeypatch.setattr(repository, "db_now", Mock(side_effect=[NOW, NOW - timedelta(seconds=1)]))
    assert _claim(claims, cur) == [], (
        "a DB-clock reversal must not hand over the selected row early"
    )
    assert writes == []


@pytest.mark.parametrize("attention_attempts,retry_at", [(3, NOW), (1, NOW + timedelta(seconds=1))])
def test_post_selection_current_metadata_cannot_bypass_budget_or_backoff(
    monkeypatch, attention_attempts, retry_at
):
    cur, claims, prior, writes = _adapter(monkeypatch)
    current = replace(
        prior.claim, attention_attempts=attention_attempts, attention_retry_at=retry_at
    )
    claims.get_in_transaction.return_value = repository.StoredWakeupClaim(current, 8)
    assert _claim(claims, cur) == []
    assert writes == []


@pytest.mark.parametrize("status", [WakeupClaimStatus.CLAIMED, WakeupClaimStatus.LINKED])
def test_new_attention_spends_first_admission_in_the_same_transaction(monkeypatch, status):
    cur, claims, prior, writes = _adapter(monkeypatch)
    if status is WakeupClaimStatus.CLAIMED:
        open_claim = WakeupClaim(
            TENANT,
            COMMITMENT,
            status,
            3,
            3,
            "previous-worker",
            NOW - timedelta(seconds=1),
            None,
            "run_unavailable",
        )
    else:
        open_claim = replace(prior.claim, status=status)
    claims.get_in_transaction.return_value = repository.StoredWakeupClaim(open_claim, 7)
    [due] = _claim(claims, cur)
    assert len(writes) == 2
    assert writes[0][1].status is WakeupClaimStatus.ATTENTION
    assert writes[0][1].attention_attempts == 0
    assert writes[1][1].attention_attempts == 1
    assert (writes[1][2].version, due.stored.version) == (8, 9)
    assert (
        due.stored.claim.claim_generation,
        due.stored.claim.attempts,
        due.stored.claim.run_id,
    ) == (3, 3, open_claim.run_id)


def test_actual_default_caller_supplies_policy_and_commits_before_return(monkeypatch):
    events = []
    cursor = object()

    @contextmanager
    def transaction(tenant_id):
        assert tenant_id == TENANT
        events.append("begin")
        yield cursor
        events.append("commit")

    adapter = PostgresManagerWakeupClaims(lambda: pytest.fail("no database connection allowed"))
    monkeypatch.setattr(adapter, "_transaction", transaction)
    internal = Mock(return_value=[])
    monkeypatch.setattr(adapter._claims, "claim_due_in_transaction", internal)
    assert (
        adapter.claim_due(
            TENANT, owner="existing-worker", lease_seconds=60, limit=1, max_attempts=3
        )
        == []
    )
    events.append("returned")
    policy = internal.call_args.kwargs.get("attention_policy")
    assert policy is not None, (
        "the composition's unchanged default constructor must enable admission"
    )
    assert (policy.max_attempts, policy.retry_seconds) == (3, 60)
    assert events == ["begin", "commit", "returned"]


def test_default_constructor_returns_committed_admission_from_the_actual_selector(monkeypatch):
    cur, claims, _, writes = _adapter(monkeypatch)
    events = []

    @contextmanager
    def transaction(tenant_id):
        events.append("begin")
        yield cur
        assert len(writes) == 1, "admission must be inside the claim transaction"
        events.append("commit")

    adapter = PostgresManagerWakeupClaims(lambda: pytest.fail("no database connection allowed"))
    monkeypatch.setattr(adapter, "_transaction", transaction)
    monkeypatch.setattr(adapter, "_claims", claims)
    [due] = adapter.claim_due(
        TENANT, owner="existing-worker", lease_seconds=60, limit=1, max_attempts=3
    )
    events.append("returned")
    assert due.version == 8 and due.claim.attention_attempts == 1
    assert events == ["begin", "commit", "returned"]
    # The real repository, called by the unchanged composition constructor, binds the
    # default budget and canonical time into the actual selection SQL.
    _, parameters = cur.queries[0]
    assert parameters[4] == 3
    assert parameters[2] == parameters[3] == parameters[5] == NOW
