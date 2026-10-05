"""Read-only stop progress, separate from the case lifecycle and delivery outcome."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class StopProgressState(StrEnum):
    NONE = "none"
    REQUESTED = "requested"
    STOPPED = "stopped"
    UNKNOWN = "unknown"


StopDelivery = Literal["none", "cancelled", "already_sent", "pending", "unknown"]


@dataclass(frozen=True, slots=True)
class StopProgress:
    state: StopProgressState
    delivery: StopDelivery


def project_stop_progress(
    *,
    requested: bool,
    pending_runs: int = 0,
    outbox_statuses: tuple[str, ...] = (),
    has_receipts: bool = False,
    authority_missing: bool = False,
) -> StopProgress:
    if not requested:
        return StopProgress(StopProgressState.NONE, "none")
    pending_delivery = any(status in {"pending", "failed", "leased"} for status in outbox_statuses)
    unknown_delivery = any(
        status
        not in {
            "pending",
            "failed",
            "leased",
            "cancelled",
            "dispatched",
            "dead_letter",
            "expired_unexecuted",
        }
        for status in outbox_statuses
    )
    delivery: StopDelivery
    if unknown_delivery or authority_missing:
        delivery = "unknown"
    elif has_receipts or "dispatched" in outbox_statuses:
        delivery = "already_sent"
    elif any(status in {"dead_letter", "expired_unexecuted"} for status in outbox_statuses):
        delivery = "unknown"
    elif pending_delivery:
        delivery = "pending"
    elif outbox_statuses:
        delivery = "cancelled"
    else:
        delivery = "none"
    state = (
        StopProgressState.UNKNOWN
        if authority_missing
        else StopProgressState.REQUESTED
        if pending_runs or pending_delivery or unknown_delivery
        else StopProgressState.STOPPED
    )
    return StopProgress(state, delivery)
