"""Port of the operational run's tool that opens a derived task (PLAN71 R2, RM-02)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_derived_task import DerivedTaskRefusal, DerivedTaskRequest
    from src.domain.interfaces.ports.sense import RunContext


@dataclass(frozen=True, slots=True)
class DerivedTaskResult:
    """열었으면 업무와 자식 Case를, 열지 않았으면 이유를 담는다.

    같은 도구 호출의 재전송은 replayed다.
    """

    opened: bool
    refusal: DerivedTaskRefusal | None = None
    task_id: str | None = None
    child_case_id: str | None = None
    run_id: str | None = None
    feature_id: str | None = None
    replayed: bool = False


class ManagerDerivedTasksPort(Protocol):
    """Opens one agent-owned task under the owner's current delegation, never a human acceptance.

    Every call verifies the live run, the bound Case and the exact current source in its own
    transaction, then reads the current delegation with its serialized read. A refused call writes
    nothing. A replay of the same tool call returns the same task; a changed request under the
    same call identity is a contract conflict.
    """

    def open(
        self,
        context: RunContext,
        request: DerivedTaskRequest,
        tool_call_id: str,
    ) -> DerivedTaskResult: ...
