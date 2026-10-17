"""Actual native input/run reporting without manufacturing a run for waiting work."""

from dataclasses import dataclass

from src.domain.interfaces.ports.manager_agent_wakeups import ManagerAgentWakeupResult


@dataclass(frozen=True, slots=True)
class ManagerAgentCaseWakeupResult(ManagerAgentWakeupResult):
    subject_id: str | None = None


@dataclass(frozen=True, slots=True)
class ManagerAgentInputOutcome:
    input_id: str
    subject_id: str | None
    run_id: str | None
    status: str
