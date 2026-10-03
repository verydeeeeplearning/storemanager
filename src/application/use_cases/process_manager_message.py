"""One bounded message-worker pass; inference remains in the canonical agent runtime."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from src.domain.entities.manager_conversation import ConversationAccess, MessageProcessingStatus
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerConversationStorePort,
    ManagerMessageProcessingPort,
    ManagerMessageRunHandoffPort,
    ManagerMessageSettlementPort,
)


@dataclass(frozen=True, slots=True)
class MessageWorkerStep:
    status: Literal[
        "waiting",
        "interpretation_requested",
        "interpretation_failed",
        "plans_requested",
        "items_pending",
        "completed",
        "failed",
    ]
    run_id: str | None = None
    result_message_id: str | None = None
    planning_runs: tuple[tuple[int, str], ...] = ()
    pending_items: tuple[int, ...] = ()


class ProcessManagerMessage:
    def __init__(
        self,
        store: ManagerConversationStorePort,
        processing: ManagerMessageProcessingPort,
        handoff: ManagerMessageRunHandoffPort,
        *,
        lease_seconds: int,
        max_attempts: int,
        settlement: ManagerMessageSettlementPort | None = None,
    ) -> None:
        if (
            type(lease_seconds) is not int
            or not 1 <= lease_seconds <= 300
            or type(max_attempts) is not int
            or not 1 <= max_attempts <= 20
        ):
            raise InvalidValue("message worker requires explicit bounded lease/attempt limits")
        self._store, self._processing, self._handoff = store, processing, handoff
        self._lease_seconds, self._max_attempts = lease_seconds, max_attempts
        self._settlement = settlement

    def execute(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        salt_version: str,
        now: datetime,
    ) -> MessageWorkerStep:
        receipt = self._store.processing_receipt(message_id, access, now=now)
        if receipt is None:
            raise PermissionDenied("accepted message processing receipt is unavailable")
        if receipt.status is MessageProcessingStatus.COMPLETED:
            return MessageWorkerStep("completed", result_message_id=receipt.result_message_id)
        if receipt.status is MessageProcessingStatus.FAILED:
            return MessageWorkerStep("failed")
        if (
            receipt.status is MessageProcessingStatus.PROCESSING
            and receipt.lease_owner == owner
            and receipt.lease_until is not None
            and now < receipt.lease_until
        ):
            receipt = self._processing.renew(
                message_id,
                access,
                owner=owner,
                expected_generation=receipt.claim_generation,
                now=now,
                lease_seconds=self._lease_seconds,
            )
        else:
            claimed = self._processing.claim(
                message_id,
                access,
                owner=owner,
                now=now,
                lease_seconds=self._lease_seconds,
                max_attempts=self._max_attempts,
            )
            if claimed is None:
                return MessageWorkerStep("waiting")
            receipt = claimed
        run_id = self._handoff.ensure(
            message_id,
            access,
            owner=owner,
            generation=receipt.claim_generation,
            salt_version=salt_version,
        )
        continuation = self._handoff.advance(
            message_id,
            access,
            owner=owner,
            generation=receipt.claim_generation,
            salt_version=salt_version,
        )
        if continuation.status == "waiting":
            return MessageWorkerStep("interpretation_requested", run_id=run_id)
        if continuation.status == "failed":
            return MessageWorkerStep("interpretation_failed", run_id=run_id)
        if self._settlement is not None:
            settled = self._settlement.settle(
                message_id,
                access,
                owner=owner,
                generation=receipt.claim_generation,
                planning_runs=continuation.planning_runs,
                pending_items=continuation.pending_items,
                now=now,
            )
            if settled is not None:
                if (
                    settled.message_id != message_id
                    or settled.tenant_id != access.tenant_id
                    or settled.claim_generation != receipt.claim_generation
                ):
                    raise PermissionDenied("message settlement returned a rebound receipt")
                if settled.status is MessageProcessingStatus.COMPLETED:
                    return MessageWorkerStep(
                        "completed", result_message_id=settled.result_message_id
                    )
                if settled.status is MessageProcessingStatus.FAILED:
                    return MessageWorkerStep("failed")
                raise InvalidValue("message settlement returned an unfinished receipt")
        return MessageWorkerStep(
            continuation.status,
            run_id=run_id,
            planning_runs=continuation.planning_runs,
            pending_items=continuation.pending_items,
        )
