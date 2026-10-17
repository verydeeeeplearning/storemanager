"""Open one derived task for an operational run (PLAN71 R2, RM-02)."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from src.domain.interfaces.ports import RunContext

if TYPE_CHECKING:
    from src.domain.entities.manager_derived_task import DerivedTaskRequest
    from src.domain.interfaces.ports.manager_derived_tasks import (
        DerivedTaskResult,
        ManagerDerivedTasksPort,
    )


class ManagerDerivedTasks:
    """The run must still be the current operational run before its task is opened.

    The delegation, the limits and the exact current source are decided inside the repository's
    own transaction. This use case only refuses a run that is no longer current.
    """

    def __init__(
        self,
        repository: ManagerDerivedTasksPort,
        *,
        assert_current: Callable[[RunContext], None],
    ) -> None:
        self._repository, self._assert_current = repository, assert_current

    def open(
        self, context: RunContext, request: DerivedTaskRequest, tool_call_id: str
    ) -> DerivedTaskResult:
        self._assert_current(context)
        return self._repository.open(context, request, tool_call_id)
