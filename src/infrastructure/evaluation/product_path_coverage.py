"""Split the 142 design slots into executed cases and not-implemented cases, with reasons.

Every slot lands in exactly one category. Executed and authored states come only from the
observation-backed ScenarioSlotLedger. A slot that has no case definition is not implemented,
and its reason is derived from the design document (execution target and existing code scope)
or stated explicitly together with the test that shows the product behavior.

Reporting never changes support: manager workload support follows MANAGER_WORKLOAD_ROUTES only.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from src.domain.errors import InvalidValue
from src.infrastructure.evaluation.feature_registry import FeatureRegistry
from src.infrastructure.evaluation.scenario_slot_ledger import ScenarioSlotLedger, SlotStatus

Category = Literal["executed_passed", "executed_failed", "authored_not_executed", "not_implemented"]
CATEGORIES: tuple[Category, ...] = (
    "executed_passed",
    "executed_failed",
    "authored_not_executed",
    "not_implemented",
)
# runner_not_built: a product path exists but no product-path runner executes this slot.
# executable_path_not_built: the design needs a new or adjacent path before a runner can act.
# oracle_outside_isolated_application: the oracle is a device, browser, receiver or contract
#   observation that this isolated-application seam does not reach.
# product_behavior_not_built: the product runs but does not do what the slot requires.
# external_condition_pending: an account, provider or owner decision outside the repository.
REASON_CODES = (
    "runner_not_built",
    "executable_path_not_built",
    "oracle_outside_isolated_application",
    "product_behavior_not_built",
    "external_condition_pending",
)
_NEW_PATH_SCOPES = frozenset({"new_contract", "new_adapter", "adjacent"})
_ISOLATED_TARGET = "isolated_application_scenario"


@dataclass(frozen=True)
class UnimplementedCase:
    """An explicit, evidence-backed reason that a design-only slot cannot be executed yet."""

    case_id: str
    reason_code: str
    detail: str
    evidence_tests: tuple[str, ...]


# Slots whose design text asks for behavior the product does not have. Each entry cites the
# existing test that shows the actual behavior, and the builder rejects an entry once its slot is
# authored or executed, so a stale claim cannot outlive the implementation.
KNOWN_NOT_IMPLEMENTED: tuple[UnimplementedCase, ...] = (
    UnimplementedCase(
        "view-016.edge",
        "product_behavior_not_built",
        "The design edge rejects duplicate and expired uploads. The product stores a repeated "
        "photo as a second submission and applies no expiry rule on upload.",
        (
            "test/integration/test_manual_check_submission_pg.py::"
            "test_the_same_photo_twice_does_not_store_twice",
        ),
    ),
)


@dataclass(frozen=True)
class SlotCoverage:
    case_id: str
    view_key: str
    category: Category
    passed: bool | None = None
    reason_code: str | None = None
    detail: str | None = None
    evidence_tests: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProductPathCoverage:
    slots: tuple[SlotCoverage, ...]
    extra_cases: tuple[SlotCoverage, ...]

    def counts(self) -> dict[str, int]:
        by_category = Counter(s.category for s in self.slots)
        return {"slots": len(self.slots), **{c: by_category[c] for c in CATEGORIES}}

    def as_record(self) -> dict[str, Any]:
        """Plain projection for later evidence records: ids, categories and reason codes only."""

        def row(slot: SlotCoverage) -> dict[str, Any]:
            return {
                "case_id": slot.case_id,
                "view_key": slot.view_key,
                "category": slot.category,
                "passed": slot.passed,
                "reason_code": slot.reason_code,
            }

        return {
            "schema": "product_path_coverage.v1",
            "counts": self.counts(),
            "slots": [row(s) for s in self.slots],
            "extra_cases": [row(s) for s in self.extra_cases],
            "not_implemented_by_reason": {
                reason: list(ids) for reason, ids in self.not_implemented_by_reason().items()
            },
        }

    def not_implemented_by_reason(self) -> dict[str, tuple[str, ...]]:
        grouped: dict[str, list[str]] = {}
        for slot in self.slots:
            if slot.category == "not_implemented" and slot.reason_code is not None:
                grouped.setdefault(slot.reason_code, []).append(slot.case_id)
        return {reason: tuple(ids) for reason, ids in sorted(grouped.items())}


def load_existing_code_scope(design_path: Path) -> Mapping[str, str]:
    """Read each view's `existing_code_scope` from the design document, not from a hand list."""
    rows = json.loads(design_path.read_text(encoding="utf-8"))["feature_applications"]
    scope = {row["view_key"]: str(row["existing_code_scope"]) for row in rows}
    if len(scope) != len(rows):
        raise InvalidValue("design document repeats a view")
    return scope


def _require_evidence_tests(root: Path, tests: Iterable[str]) -> None:
    for node in tests:
        path, _, name = node.partition("::")
        file = root / path
        if not name or not file.is_file() or f"def {name}(" not in file.read_text("utf-8"):
            raise InvalidValue(f"evidence test does not exist: {node}")


def _derived_reason(target: str, scope: str) -> tuple[str, str]:
    if target != _ISOLATED_TARGET:
        reason = "oracle_outside_isolated_application"
    elif scope in _NEW_PATH_SCOPES:
        reason = "executable_path_not_built"
    else:
        reason = "runner_not_built"
    return reason, f"derived from design: existing_code_scope={scope}, evaluate_target={target}"


def build_product_path_coverage(
    registry: FeatureRegistry,
    ledger: ScenarioSlotLedger,
    existing_code_scope: Mapping[str, str],
    unimplemented: tuple[UnimplementedCase, ...] = (),
    *,
    repo_root: Path | None = None,
) -> ProductPathCoverage:
    slot_ids = set(registry.scenario_ids)
    explicit: dict[str, UnimplementedCase] = {}
    for item in unimplemented:
        if item.case_id in explicit:
            raise InvalidValue("duplicate not-implemented reason for one slot")
        if item.case_id not in slot_ids:
            raise InvalidValue("not-implemented reason names an unknown scenario slot")
        if item.reason_code not in REASON_CODES:
            raise InvalidValue("not-implemented reason uses an unknown reason code")
        if not item.detail.strip():
            raise InvalidValue("not-implemented reason needs a detail")
        if repo_root is not None:
            _require_evidence_tests(repo_root, item.evidence_tests)
        explicit[item.case_id] = item
    states = {s.case_id: s for s in ledger.slots}
    for case_id in explicit:
        if states[case_id].state != "design_only":
            raise InvalidValue("a not-implemented reason names a slot that is not design-only")

    def categorize(status: SlotStatus) -> SlotCoverage:
        if status.state == "executed":
            category: Category = "executed_passed" if status.passed else "executed_failed"
            return SlotCoverage(status.case_id, status.view_key, category, status.passed)
        if status.state == "authored":
            return SlotCoverage(status.case_id, status.view_key, "authored_not_executed")
        item = explicit.get(status.case_id)
        if item is not None:
            return SlotCoverage(
                status.case_id,
                status.view_key,
                "not_implemented",
                reason_code=item.reason_code,
                detail=item.detail,
                evidence_tests=item.evidence_tests,
            )
        feature = registry.feature(status.view_key)
        reason, detail = _derived_reason(
            feature.evaluate_target, existing_code_scope[status.view_key]
        )
        return SlotCoverage(
            status.case_id, status.view_key, "not_implemented", reason_code=reason, detail=detail
        )

    return ProductPathCoverage(
        tuple(categorize(s) for s in ledger.slots),
        tuple(categorize(s) for s in ledger.extra_cases),
    )
