import pytest
from src.domain.entities.wakeup_commitment import NextCheckState
from src.domain.services.manager_next_check_display import (
    NextCheckConsumerState,
    next_check_display,
)


@pytest.mark.parametrize("ledger", list(NextCheckState))
@pytest.mark.parametrize("consumer", list(NextCheckConsumerState))
def test_display_requires_both_registered_commitment_and_live_consumer(ledger, consumer):
    display = next_check_display(ledger, consumer)
    if ledger not in {NextCheckState.SCHEDULED, NextCheckState.OVERDUE}:
        assert display.value == ledger.value
    elif consumer is NextCheckConsumerState.DISCONNECTED:
        assert display.value == "disconnected"
    elif consumer is NextCheckConsumerState.DELAYED:
        assert display.value == "delayed"
    else:
        assert display.value == ledger.value
