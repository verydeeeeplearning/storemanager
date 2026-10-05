"""A registered wakeup is a promise only while its consumer is connected and live."""

from enum import StrEnum

from src.domain.entities.wakeup_commitment import NextCheckState


class NextCheckConsumerState(StrEnum):
    DISCONNECTED = "disconnected"
    DELAYED = "delayed"
    HEALTHY = "healthy"


class NextCheckDisplay(StrEnum):
    NONE = "none"
    SCHEDULED = "scheduled"
    OVERDUE = "overdue"
    UNREGISTERED = "unregistered"
    MISMATCH = "mismatch"
    ORPHANED = "orphaned"
    DISCONNECTED = "disconnected"
    DELAYED = "delayed"


def next_check_display(
    ledger: NextCheckState, consumer: NextCheckConsumerState
) -> NextCheckDisplay:
    if ledger not in {NextCheckState.SCHEDULED, NextCheckState.OVERDUE}:
        return NextCheckDisplay(ledger.value)
    if consumer is not NextCheckConsumerState.HEALTHY:
        return NextCheckDisplay(consumer.value)
    return NextCheckDisplay(ledger.value)
