"""One context-local deadline for every manager piece in the active tick request."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from math import isfinite
from time import monotonic

from src.domain.errors import InvalidValue

_REQUEST_DEADLINE: ContextVar[float | None] = ContextVar("manager_request_deadline", default=None)


def manager_request_deadline() -> float:
    deadline = _REQUEST_DEADLINE.get()
    if deadline is None:
        raise InvalidValue("manager execution requires its actual tick request window")
    return deadline


@contextmanager
def manager_request_window(
    timeout_seconds: float, *, clock: Callable[[], float] = monotonic
) -> Iterator[None]:
    now = clock()
    if not isfinite(timeout_seconds) or timeout_seconds <= 0 or not isfinite(now):
        raise InvalidValue("manager request window must be finite and positive")
    token = _REQUEST_DEADLINE.set(now + timeout_seconds)
    try:
        yield
    finally:
        _REQUEST_DEADLINE.reset(token)
