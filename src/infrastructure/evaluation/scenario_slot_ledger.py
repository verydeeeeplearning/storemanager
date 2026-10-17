"""Observation-backed state of every registered scenario slot.

A slot is design_only until a case definition with its exact id is authored, and executed
only when an isolated-application observation bound to that authored case carries a verdict
from every required oracle. Protocol doubles, semantic-only runs and skipped or unknown
oracles never count. Extra cases (security, recovery) are reported separately and never
promote a design slot.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import FeatureEvalCaseV1, FeatureEvalObservationV1
from src.infrastructure.evaluation.feature_registry import FeatureRegistry

SlotState = Literal["design_only", "authored", "executed"]


@dataclass(frozen=True)
class ExecutionEvidence:
    """A case definition and the observation one runner attempt returned for it."""

    case: FeatureEvalCaseV1
    observation: FeatureEvalObservationV1


@dataclass(frozen=True)
class SlotStatus:
    case_id: str
    view_key: str
    state: SlotState
    passed: bool | None = None


def binds_case(evidence: ExecutionEvidence) -> bool:
    case, observation = evidence.case, evidence.observation
    return (case.case_id, case.case_revision, case.content_digest) == (
        observation.case_id,
        observation.case_revision,
        observation.case_digest,
    )


def is_product_path_execution(evidence: ExecutionEvidence) -> bool:
    """True only when the isolated application ran and every required oracle gave a verdict."""
    case, observation = evidence.case, evidence.observation
    return (
        binds_case(evidence)
        and observation.evaluation_scope == "isolated_application"
        and not observation.skipped_checks
        and "unsupported_scenario" not in observation.error_codes
        and {r.assertion_ref for r in observation.oracle_results} == set(case.required_assertions)
        and all(r.status in ("passed", "failed") for r in observation.oracle_results)
    )


@dataclass(frozen=True)
class ScenarioSlotLedger:
    slots: tuple[SlotStatus, ...]
    extra_cases: tuple[SlotStatus, ...]

    def counts(self) -> dict[str, int]:
        return {
            "slots": len(self.slots),
            "design_only": sum(s.state == "design_only" for s in self.slots),
            "authored": sum(s.state == "authored" for s in self.slots),
            "executed": sum(s.state == "executed" for s in self.slots),
            "extra_authored": sum(s.state == "authored" for s in self.extra_cases),
            "extra_executed": sum(s.state == "executed" for s in self.extra_cases),
        }


def build_scenario_slot_ledger(
    registry: FeatureRegistry, evidence: Iterable[ExecutionEvidence]
) -> ScenarioSlotLedger:
    verdicts: dict[str, bool] = {}
    for item in evidence:
        registry.validate_case(item.case)
        if not binds_case(item):
            raise InvalidValue("observation does not bind the authored case content")
        if is_product_path_execution(item):
            verdicts[item.case.case_id] = verdicts.get(item.case.case_id, True) and (
                item.observation.passes(item.case)
            )
    authored = set(registry.authored_case_ids)

    def status(case_id: str, view_key: str) -> SlotStatus:
        if case_id in verdicts:
            return SlotStatus(case_id, view_key, "executed", verdicts[case_id])
        return SlotStatus(case_id, view_key, "authored" if case_id in authored else "design_only")

    slots = tuple(
        status(slot.case_id, feature.view_key)
        for feature in registry.features
        for slot in feature.slots
    )
    slot_ids = {s.case_id for s in slots}
    extra_views = {
        c.case_id: c.view_key for c in registry.authored_cases if c.case_id not in slot_ids
    }
    return ScenarioSlotLedger(
        slots, tuple(status(case_id, view) for case_id, view in extra_views.items())
    )
