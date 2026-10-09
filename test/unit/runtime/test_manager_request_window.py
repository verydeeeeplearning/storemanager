"""The manager's live deadline belongs to one request, never to a worker singleton."""

import contextvars

import pytest
from src.domain.errors import InvalidValue


def test_manager_request_deadline_is_required_and_nested_windows_restore():
    from src.infrastructure.runtime.manager_request_window import (
        manager_request_deadline,
        manager_request_window,
    )

    with pytest.raises(InvalidValue):
        manager_request_deadline()
    with manager_request_window(900, clock=lambda: 10):
        assert manager_request_deadline() == 910
        with manager_request_window(500, clock=lambda: 40):
            assert manager_request_deadline() == 540
        assert manager_request_deadline() == 910
        with pytest.raises(InvalidValue):
            contextvars.Context().run(manager_request_deadline)
    with pytest.raises(InvalidValue):
        manager_request_deadline()


@pytest.mark.parametrize("seconds", [0, -1, float("nan"), float("inf")])
def test_invalid_request_windows_do_not_open(seconds):
    from src.infrastructure.runtime.manager_request_window import manager_request_window

    with pytest.raises(InvalidValue), manager_request_window(seconds, clock=lambda: 0):
        pytest.fail("invalid request opened")
