"""PLAN_70 message worker allocates a run or publishes a store question only."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.process_manager_agent_message import ProcessManagerAgentMessage
from src.domain.entities.manager_conversation import ConversationAccess, MessageProcessingStatus
from src.domain.interfaces.ports import ManagerAgentWakeupResult


@pytest.mark.parametrize("status", ["created", "existing", "waiting", "selection_required"])
def test_worker_uses_wakeup_authority_and_does_not_call_an_agent_directly(status):
    tenant, actor, store = (str(uuid4()) for _ in range(3))
    access = ConversationAccess(tenant, actor, frozenset({store}), "owner")
    receipt = SimpleNamespace(status=MessageProcessingStatus.PENDING, claim_generation=0)
    calls = []
    processing = SimpleNamespace(
        processing_receipt=lambda *_args, **_kwargs: receipt,
        claim_or_renew=lambda *_args, **_kwargs: SimpleNamespace(claim_generation=1),
    )
    run = str(uuid4()) if status in {"created", "existing"} else None
    wakeups = SimpleNamespace(
        ensure_message=lambda *_args, **_kwargs: ManagerAgentWakeupResult(status, run)
    )
    messages = SimpleNamespace(
        bound_run=lambda *_args, **_kwargs: None,
        request_store_selection=lambda *_args, **_kwargs: calls.append("question") or "result-id",
        run_state=lambda *_args, **_kwargs: "running",
        finish_terminal=lambda *_args, **_kwargs: calls.append("terminal"),
    )
    worker = ProcessManagerAgentMessage(
        processing, wakeups, messages, lease_seconds=120, max_attempts=3
    )
    result = worker.execute(
        str(uuid4()), access, owner="worker", salt_version="v1", now=datetime.now(UTC)
    )
    if status == "selection_required":
        assert result.status == "completed" and result.result_message_id == "result-id"
        assert calls == ["question"]
    elif status == "waiting":
        assert result.status == "waiting" and not calls
    else:
        assert result.status == "run_requested" and result.run_id == run and not calls


def test_existing_run_does_not_spend_another_message_claim_attempt():
    tenant, actor, store, run = (str(uuid4()) for _ in range(4))
    access = ConversationAccess(tenant, actor, frozenset({store}), "owner")

    def never_claim(*_args, **_kwargs):
        raise AssertionError("existing graph execution cannot consume another source attempt")

    processing = SimpleNamespace(
        processing_receipt=lambda *_args, **_kwargs: SimpleNamespace(
            status=MessageProcessingStatus.PROCESSING, claim_generation=19
        ),
        claim_or_renew=never_claim,
    )
    messages = SimpleNamespace(
        bound_run=lambda *_args, **_kwargs: run,
        run_state=lambda *_args, **_kwargs: "running",
    )
    worker = ProcessManagerAgentMessage(
        processing, SimpleNamespace(), messages, lease_seconds=120, max_attempts=3
    )
    result = worker.execute(
        str(uuid4()), access, owner="worker", salt_version="v1", now=datetime.now(UTC)
    )
    assert result.status == "run_requested" and result.run_id == run
