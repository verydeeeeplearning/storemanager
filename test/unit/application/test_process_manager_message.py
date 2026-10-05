"""One worker pass claims/renews ownership and requests the canonical interpretation run."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation import MessageProcessingStatus
from src.domain.entities.manager_interpretation import ManagerMessageContinuation


def test_worker_restarts_with_same_generation_and_terminal_receipt_skips_allocation():
    from src.application.use_cases.process_manager_message import ProcessManagerMessage

    now = datetime.now(UTC)
    receipt = SimpleNamespace(
        status=MessageProcessingStatus.PENDING,
        claim_generation=0,
        lease_owner=None,
        lease_until=None,
        result_message_id=None,
    )
    seen = []

    def claim(*args, **kwargs):
        receipt.status = MessageProcessingStatus.PROCESSING
        receipt.claim_generation = 1
        receipt.lease_owner = "worker"
        receipt.lease_until = now + timedelta(seconds=30)
        seen.append("claim")
        return receipt

    storage = SimpleNamespace(processing_receipt=lambda *a, **k: receipt)

    def acquire(*args, **kwargs):
        if receipt.claim_generation != kwargs["expected_generation"]:
            return None
        if receipt.status is MessageProcessingStatus.PROCESSING:
            seen.append("renew")
            return receipt
        return claim(*args, **kwargs)

    processing = SimpleNamespace(
        claim=claim,
        renew=lambda *a, **k: seen.append("renew") or receipt,
        claim_or_renew=acquire,
    )
    handoff = SimpleNamespace(
        ensure=lambda *a, **k: seen.append(("run", k["generation"])) or "run-id",
        advance=lambda *a, **k: ManagerMessageContinuation("waiting"),
    )

    def instance():
        return ProcessManagerMessage(storage, processing, handoff, lease_seconds=30, max_attempts=3)

    first = instance().execute("message", object(), owner="worker", salt_version="v1", now=now)
    assert first.status == "interpretation_requested" and first.run_id == "run-id"
    assert (
        instance().execute("message", object(), owner="worker", salt_version="v1", now=now) == first
    )
    assert seen == ["claim", ("run", 1), "renew", ("run", 1)]
    receipt.status = MessageProcessingStatus.COMPLETED
    receipt.result_message_id = "result"
    completed = instance().execute("message", object(), owner="worker", salt_version="v1", now=now)
    assert completed.status == "completed" and completed.result_message_id == "result"
    assert len(seen) == 4


@pytest.mark.parametrize("change", [None, "message", "tenant", "generation", "unfinished"])
def test_worker_accepts_only_matching_durable_terminal_settlement(change):
    from src.application.use_cases.process_manager_message import ProcessManagerMessage
    from src.domain.errors import InvalidValue, PermissionDenied

    now = datetime.now(UTC)
    source = SimpleNamespace(
        status=MessageProcessingStatus.PROCESSING,
        claim_generation=1,
        lease_owner="worker",
        lease_until=now + timedelta(seconds=30),
    )
    access = SimpleNamespace(tenant_id="tenant")
    settled = SimpleNamespace(
        message_id="message",
        tenant_id="tenant",
        claim_generation=1,
        status=MessageProcessingStatus.COMPLETED,
        result_message_id=str(uuid4()),
    )
    if change in {"message", "tenant", "generation"}:
        setattr(
            settled,
            {"message": "message_id", "tenant": "tenant_id", "generation": "claim_generation"}[
                change
            ],
            "wrong",
        )
    elif change == "unfinished":
        settled.status = MessageProcessingStatus.PROCESSING
    worker = ProcessManagerMessage(
        SimpleNamespace(processing_receipt=lambda *a, **k: source),
        SimpleNamespace(renew=lambda *a, **k: source, claim_or_renew=lambda *a, **k: source),
        SimpleNamespace(
            ensure=lambda *a, **k: "interpretation",
            advance=lambda *a, **k: ManagerMessageContinuation(
                "plans_requested", ((0, str(uuid4())),)
            ),
        ),
        settlement=SimpleNamespace(settle=lambda *a, **k: settled),
        lease_seconds=30,
        max_attempts=3,
    )
    if change:
        with pytest.raises((PermissionDenied, InvalidValue)):
            worker.execute("message", access, owner="worker", salt_version="v1", now=now)
    else:
        result = worker.execute("message", access, owner="worker", salt_version="v1", now=now)
        assert (
            result.status == "completed" and result.result_message_id == settled.result_message_id
        )


@pytest.mark.parametrize(
    "lease_seconds,db_elapsed,host_skew,expected_generation",
    [(10, 2, 900, 1), (1, 2, -900, 2)],
)
def test_default_worker_defers_live_or_reclaim_choice_to_actual_processing_clock(
    lease_seconds, db_elapsed, host_skew, expected_generation
):
    from src.application.use_cases.process_manager_message import ProcessManagerMessage

    from test.unit.domain.test_manager_conversation_contracts import MESSAGE, NOW, access
    from test.unit.infrastructure.test_manager_message_processing_clock import (
        MemoryProcessing,
        live,
    )

    repo = MemoryProcessing(live(lease_seconds=lease_seconds))
    repo.clock += timedelta(seconds=db_elapsed)
    generations = []
    handoff = SimpleNamespace(
        ensure=lambda *a, **k: generations.append(k["generation"]) or "existing-canonical-run",
        advance=lambda *a, **k: ManagerMessageContinuation("waiting"),
    )
    worker = ProcessManagerMessage(repo, repo, handoff, lease_seconds=30, max_attempts=3)
    step = worker.execute(
        MESSAGE,
        access(),
        owner="worker",
        salt_version="v1",
        now=NOW + timedelta(seconds=host_skew),
    )
    assert step.status == "interpretation_requested"
    assert generations == [expected_generation]
    assert repo.receipt.claim_generation == expected_generation
    assert repo.receipt.lease_until == repo.clock + timedelta(seconds=30)
