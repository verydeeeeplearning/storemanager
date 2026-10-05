import pytest
from src.domain.services.manager_next_check_display import NextCheckConsumerState
from src.infrastructure.composition import parts


@pytest.mark.parametrize(
    "enabled,configured,delayed,expected",
    [
        (False, True, False, NextCheckConsumerState.DISCONNECTED),
        (True, False, False, NextCheckConsumerState.DISCONNECTED),
        (True, True, True, NextCheckConsumerState.DELAYED),
        (True, True, False, NextCheckConsumerState.HEALTHY),
    ],
)
def test_only_an_assembled_live_worker_makes_a_recheck_promise(
    monkeypatch, enabled, configured, delayed, expected
):
    monkeypatch.setenv("MANAGER_WAKEUPS_ENABLED", "1" if enabled else "0")
    monkeypatch.setattr(parts, "manager_message_worker_configured", lambda: configured)
    monkeypatch.setattr(parts, "manager_worker_delayed", lambda: delayed)
    assert parts.manager_next_check_consumer() is expected
