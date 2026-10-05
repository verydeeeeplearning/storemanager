"""Actual processing methods against a stateful cursor, without a PG connection."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import timedelta
from threading import RLock

import pytest
from src.domain.entities.manager_conversation import (
    MessageProcessingStatus,
    claim_message_processing,
    require_conversation_access,
)
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.persistence.manager_message_processing import (
    PostgresManagerMessageProcessingRepository,
)
from test.unit.domain.test_manager_conversation_contracts import (
    MESSAGE,
    NOW,
    RESULT,
    access,
    conversation,
    pending,
)


class MemoryProcessing(PostgresManagerMessageProcessingRepository):
    """SQL state is durable across method calls; real methods choose every transition.

    The cursor models only message/receipt reads and the existing UPDATE. It does
    not prove SQL triggers, RLS or real DB locking. Those require the owning PG tests.
    """

    def __init__(self, receipt=None):
        super().__init__(self.no_connection, maintenance_conn_factory=self.no_connection)
        self.receipt = receipt if receipt is not None else pending()
        self.clock = NOW
        self.conversation = conversation()
        self.source_expires_at = self.conversation.expires_at
        self.lock = RLock()
        self.lock_wait = timedelta()
        self.load_wait = timedelta()
        self.loads = []
        self.writes = 0
        self.authorized = True
        self.role = "user"

    @staticmethod
    def no_connection():
        raise AssertionError("unit tests must never open a PG connection")

    @contextmanager
    def _session(self, granted):
        with self.lock:
            if not self.authorized:
                raise PermissionDenied("current membership was revoked")
            yield self

    def _load(self, cur, conversation_id, granted, *, now, lock=False, write=False):
        assert conversation_id == self.conversation.conversation_id
        self.loads.append((now, lock, write))
        self.clock += self.load_wait
        self.load_wait = timedelta()
        require_conversation_access(self.conversation, granted, now=now, for_write=write)
        return self.conversation

    def execute(self, sql, params=()):
        if sql.startswith("SELECT clock_timestamp()"):
            self.row = {"now": self.clock}
        elif "FROM agent_conversation_messages" in sql:
            self.row = {
                "conversation_id": self.conversation.conversation_id,
                "role": self.role,
                "source_expires_at": self.source_expires_at,
            }
        elif sql.startswith("SELECT * FROM agent_message_processing"):
            if "FOR UPDATE" in sql:
                self.clock += self.lock_wait
                self.lock_wait = timedelta()
            self.row = asdict(self.receipt)
            self.row["status"] = self.receipt.status.value
        elif sql.startswith("UPDATE agent_message_processing"):
            availability = params[2]
            if params[0] == "pending":
                availability = max(availability, self.clock + timedelta(microseconds=1))
            self.receipt = replace(
                self.receipt,
                status=MessageProcessingStatus(params[0]),
                available_at=availability,
                claim_generation=params[4],
                attempts=params[5],
                lease_owner=params[6],
                lease_until=params[7],
                result_message_id=params[8],
                error_code=params[9],
            )
            self.writes += 1
            self.row = asdict(self.receipt)
            self.row["status"] = self.receipt.status.value
        else:
            raise AssertionError(f"unexpected unit SQL: {sql}")
        return self

    def fetchone(self):
        return self.row


def live(*, lease_seconds=10, owner="worker"):
    return claim_message_processing(
        pending(), owner=owner, now=NOW, lease_seconds=lease_seconds, max_attempts=3
    )


def acquire(repo, *, generation=None, owner="worker", host_now=NOW, **changes):
    return repo.claim_or_renew(
        MESSAGE,
        access(),
        owner=owner,
        expected_generation=repo.receipt.claim_generation if generation is None else generation,
        now=host_now,
        lease_seconds=30,
        max_attempts=changes.get("max_attempts", 3),
    )


@pytest.mark.parametrize("skew", [timedelta(minutes=-15), timedelta(minutes=15)])
def test_atomic_pending_acquire_uses_db_clock_for_the_new_lease(skew):
    repo = MemoryProcessing()
    acquired = acquire(repo, generation=0, host_now=NOW + skew)
    assert acquired is not None
    assert (acquired.claim_generation, acquired.attempts) == (1, 1)
    assert acquired.lease_until == NOW + timedelta(seconds=30)


@pytest.mark.parametrize("skew", [timedelta(minutes=-15), timedelta(minutes=15)])
def test_atomic_live_same_owner_renews_without_new_attempt_under_host_skew(skew):
    repo = MemoryProcessing(live())
    repo.clock += timedelta(seconds=2)
    renewed = acquire(repo, host_now=NOW + skew)
    assert renewed is not None
    assert (renewed.claim_generation, renewed.attempts, renewed.available_at) == (1, 1, NOW)
    assert renewed.lease_until == repo.clock + timedelta(seconds=30)


def test_expired_same_owner_is_reclaimed_in_a_new_generation_under_slow_host():
    repo = MemoryProcessing(live(lease_seconds=1))
    repo.clock += timedelta(seconds=2)
    reclaimed = acquire(repo, host_now=NOW - timedelta(minutes=15))
    assert reclaimed is not None
    assert (reclaimed.claim_generation, reclaimed.attempts) == (2, 2)
    assert reclaimed.lease_until == repo.clock + timedelta(seconds=30)


@pytest.mark.parametrize("case", ["other_owner", "changed_generation", "future_retry"])
def test_atomic_acquire_waits_without_overwriting_current_or_future_work(case):
    repo = MemoryProcessing(live(owner="other") if case == "other_owner" else pending())
    if case == "future_retry":
        repo.receipt = replace(repo.receipt, available_at=NOW + timedelta(minutes=5))
    original = repo.receipt
    acquired = acquire(
        repo,
        generation=99 if case == "changed_generation" else repo.receipt.claim_generation,
        host_now=NOW + timedelta(days=2),
    )
    assert acquired is None
    assert repo.receipt == original and repo.writes == 0


@pytest.mark.parametrize(
    "status", [MessageProcessingStatus.COMPLETED, MessageProcessingStatus.FAILED]
)
def test_atomic_terminal_does_not_reopen_processing(status):
    repo = MemoryProcessing(
        replace(
            pending(),
            status=status,
            result_message_id=RESULT if status is MessageProcessingStatus.COMPLETED else None,
            error_code="model_failed" if status is MessageProcessingStatus.FAILED else None,
        )
    )
    original = repo.receipt
    assert acquire(repo) is None
    assert repo.receipt == original and repo.writes == 0


@pytest.mark.parametrize("generation", [True, -1, 1.5, "1", None])
def test_atomic_expected_generation_requires_a_nonnegative_real_integer(generation):
    repo = MemoryProcessing()
    with pytest.raises(InvalidValue):
        repo.claim_or_renew(
            MESSAGE,
            access(),
            owner="worker",
            expected_generation=generation,
            now=NOW,
            lease_seconds=30,
            max_attempts=3,
        )
    assert repo.writes == 0


def test_two_atomic_acquires_with_the_same_observed_generation_claim_only_once():
    repo = MemoryProcessing()
    with ThreadPoolExecutor(max_workers=2) as pool:
        acquired = list(pool.map(lambda _: acquire(repo, generation=0), range(2)))
    assert sum(receipt is not None for receipt in acquired) == 1
    assert (repo.receipt.claim_generation, repo.receipt.attempts, repo.writes) == (1, 1, 1)


def test_legacy_claim_keeps_live_same_owner_waiting_without_implicit_renew():
    repo = MemoryProcessing(live())
    original = repo.receipt
    assert (
        repo.claim(MESSAGE, access(), owner="worker", now=NOW, lease_seconds=30, max_attempts=3)
        is None
    )
    assert repo.receipt == original and repo.writes == 0


@pytest.mark.parametrize("skew", [timedelta(minutes=-15), timedelta(minutes=15)])
def test_direct_renew_uses_db_current_lease_time(skew):
    repo = MemoryProcessing(live())
    repo.clock += timedelta(seconds=2)
    renewed = repo.renew(
        MESSAGE,
        access(),
        owner="worker",
        expected_generation=1,
        now=NOW + skew,
        lease_seconds=30,
    )
    assert renewed.lease_until == repo.clock + timedelta(seconds=30)
    assert (renewed.claim_generation, renewed.attempts) == (1, 1)


@pytest.mark.parametrize("method", ["renew", "fail"])
def test_direct_write_cannot_revive_an_expired_db_lease_with_slow_host(method):
    repo = MemoryProcessing(live(lease_seconds=1))
    repo.clock += timedelta(seconds=2)
    values = dict(owner="worker", expected_generation=1, now=NOW - timedelta(minutes=15))
    values.update(lease_seconds=30) if method == "renew" else values.update(
        error_code="model_failed", max_attempts=3
    )
    original = repo.receipt
    with pytest.raises(IllegalTransition):
        getattr(repo, method)(MESSAGE, access(), **values)
    assert repo.receipt == original and repo.writes == 0


@pytest.mark.parametrize("skew", [timedelta(minutes=-15), timedelta(minutes=15)])
def test_fail_preserves_absolute_request_retry_but_uses_db_lease_freshness(skew):
    repo = MemoryProcessing(live())
    repo.clock += timedelta(seconds=2)
    requested_at = NOW + skew
    retry_at = requested_at + timedelta(microseconds=1)
    retried = repo.fail(
        MESSAGE,
        access(),
        owner="worker",
        expected_generation=1,
        now=requested_at,
        error_code="model_timeout",
        max_attempts=3,
        retry_at=retry_at,
    )
    assert retried.status is MessageProcessingStatus.PENDING
    assert retried.available_at == max(retry_at, repo.clock + timedelta(microseconds=1))
    assert (retried.claim_generation, retried.attempts) == (1, 1)


def test_worker_receipt_read_uses_db_ttl_and_keeps_archived_terminal_read_mode():
    repo = MemoryProcessing(
        replace(pending(), status=MessageProcessingStatus.FAILED, error_code="model_failed")
    )
    repo.conversation = replace(repo.conversation, status="archived")
    assert repo.processing_receipt(MESSAGE, access(), now=NOW + timedelta(days=2)) == repo.receipt
    assert all(not write and not lock for _, lock, write in repo.loads)


def test_worker_receipt_read_cannot_use_slow_host_to_extend_expired_retention():
    repo = MemoryProcessing()
    repo.clock = repo.conversation.expires_at
    with pytest.raises(PermissionDenied):
        repo.processing_receipt(MESSAGE, access(), now=NOW)


@pytest.mark.parametrize("operation", ["claim", "claim_or_renew", "renew", "fail"])
def test_processing_rechecks_retention_after_the_actual_last_lock(operation):
    repo = MemoryProcessing(pending() if operation in {"claim", "claim_or_renew"} else live())
    repo.conversation = replace(repo.conversation, expires_at=NOW + timedelta(seconds=1))
    repo.lock_wait = timedelta(seconds=2)
    kwargs = dict(owner="worker", now=NOW)
    if operation != "claim":
        kwargs["expected_generation"] = repo.receipt.claim_generation
    if operation != "fail":
        kwargs["lease_seconds"] = 30
    if operation != "renew":
        kwargs["max_attempts"] = 3
    if operation == "fail":
        kwargs["error_code"] = "model_failed"
    with pytest.raises(PermissionDenied):
        getattr(repo, operation)(MESSAGE, access(), **kwargs)
    assert repo.writes == 0


def test_atomic_exhaustion_is_saved_without_returning_a_processing_grant():
    repo = MemoryProcessing(live(lease_seconds=1))
    repo.clock += timedelta(seconds=2)
    assert acquire(repo, max_attempts=1) is None
    assert repo.receipt.status is MessageProcessingStatus.FAILED
    assert repo.receipt.error_code == "attempt_limit" and repo.receipt.attempts == 1


def test_atomic_acquire_cannot_bypass_current_session_authority():
    repo = MemoryProcessing()
    repo.authorized = False
    with pytest.raises(PermissionDenied):
        acquire(repo)
    assert repo.writes == 0


def test_actual_private_source_expiry_is_checked_after_receipt_lock_wait():
    repo = MemoryProcessing()
    repo.source_expires_at = NOW + timedelta(seconds=1)
    repo.lock_wait = timedelta(seconds=2)
    with pytest.raises(PermissionDenied):
        acquire(repo, generation=0)
    assert repo.writes == 0
