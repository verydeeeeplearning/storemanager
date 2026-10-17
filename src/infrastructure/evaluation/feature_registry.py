"""Validate PLAN71 scope without enabling product workloads or marking cases run."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    FeatureEvalCaseV1,
)
from src.domain.interfaces.ports import (
    require_feature_eval_tuple as require_tuple,
)


@dataclass(frozen=True)
class DesignSlot:
    case_id: str
    fixture_status: str = "design_only"


@dataclass(frozen=True)
class FeatureRegistration:
    view_key: str
    canonical_ids: tuple[str, ...]
    kind: str
    slots: tuple[DesignSlot, ...]
    name: str = ""
    # AP-01 contract: execution type, source, oracle and the reason the view is still design-only.
    runtime_patterns: tuple[str, ...] = ()
    evaluate_target: str = ""
    source_contract: str = ""
    oracle: str = ""
    change_needed: str = ""


@dataclass(frozen=True)
class FeatureRegistry:
    features: tuple[FeatureRegistration, ...]
    source_ids: tuple[str, ...]

    # Design registration confers no workload support or execution evidence. Both fields stay
    # empty by construction: support comes from MANAGER_WORKLOAD_ROUTES and execution from the
    # observation-backed ScenarioSlotLedger.
    supported_workloads: tuple[str, ...] = ()
    authored_cases: tuple[FeatureEvalCaseV1, ...] = ()
    executed_case_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.supported_workloads or self.executed_case_ids:
            raise InvalidValue("a scope registry carries no workload support or execution claim")

    @property
    def authored_case_ids(self) -> tuple[str, ...]:
        return tuple(sorted({case.case_id for case in self.authored_cases}))

    @property
    def registered_case_ids(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((*self.scenario_ids, *self.authored_case_ids)))

    @property
    def scenario_ids(self) -> tuple[str, ...]:
        return tuple(slot.case_id for f in self.features for slot in f.slots)

    def feature(self, view_key: str) -> FeatureRegistration:
        for feature in self.features:
            if feature.view_key == view_key:
                return feature
        raise InvalidValue("unregistered feature")

    def validate_case(self, case: FeatureEvalCaseV1) -> None:
        feature = self.feature(case.view_key)
        if (
            case.case_id not in self.registered_case_ids
            or case.canonical_ids != feature.canonical_ids
        ):
            raise InvalidValue("case scope does not match canonical feature registration")
        authored = [
            c
            for c in self.authored_cases
            if (c.case_id, c.case_revision) == (case.case_id, case.case_revision)
        ]
        # A design slot id alone admits no content: the definition must be authored first.
        if not authored:
            raise InvalidValue("case is not authored in the registry")
        if authored[0].content_digest != case.content_digest:
            raise InvalidValue("case content differs from authored registration")

    def with_authored_cases(self, cases: tuple[FeatureEvalCaseV1, ...]) -> FeatureRegistry:
        """Explicit server-side authoring, including additional security/recovery cases.

        Registration is not execution approval; the authenticated fixture resolver
        still verifies the review and executor attestation before any invocation.
        """
        if not isinstance(cases, tuple):
            raise InvalidValue("authored cases must be immutable")
        combined = (*self.authored_cases, *cases)
        if len({(c.case_id, c.case_revision) for c in combined}) != len(combined):
            raise InvalidValue("duplicate authored case revision")
        for case in cases:
            if case.canonical_ids != self.feature(case.view_key).canonical_ids:
                raise InvalidValue("authored case changes canonical scope")
        return replace(self, authored_cases=combined)

    @classmethod
    def from_documents(cls, design: dict[str, Any], inventory: dict[str, Any]) -> FeatureRegistry:
        try:
            rows = design["feature_applications"]
            views = inventory["features"]
            sources = inventory["canonical_source_map"]
            expected = {f"view-{n:03}" for n in range(1, 72)}
            if (
                len(rows) != 71
                or len(views) != 71
                or {r["view_key"] for r in rows} != expected
                or {r["view_key"] for r in views} != expected
            ):
                raise InvalidValue("PLAN71 requires exactly 71 unique views")
            indexed = {r["view_key"]: r for r in views}
            features = []
            for row in rows:
                key = row["view_key"]
                ids = tuple(row["canonical_ids"])
                require_tuple(ids, "canonical_ids")
                if (
                    not ids
                    or len(set(ids)) != len(ids)
                    or ids != tuple(indexed[key]["canonical_ids"])
                ):
                    raise InvalidValue("canonical IDs differ between design and inventory")
                _require_design_only(row)
                scenarios = row["scenarios"]
                if (
                    len(scenarios) != 2
                    or {s["id"] for s in scenarios} != {key + ".normal", key + ".edge"}
                    or any(s["fixture_status"] != "design_only" for s in scenarios)
                ):
                    raise InvalidValue("design requires two unexecuted scenario slots per view")
                features.append(
                    FeatureRegistration(
                        key,
                        ids,
                        row["kind"],
                        tuple(DesignSlot(s["id"]) for s in scenarios),
                        row["name"],
                        tuple(row["runtime_patterns"]),
                        row["evaluate_target"],
                        row["input_contract"] + " -> " + row["authoritative_state"],
                        row["completion_oracle"],
                        row["application_change"],
                    )
                )
            source_ids = tuple(r["id"] for r in sources)
            require_tuple(source_ids, "source_ids")
            if len(source_ids) != 165 or len(set(source_ids)) != 165:
                raise InvalidValue("PLAN71 requires exactly 165 unique source IDs")
            by_view = {f.view_key: f for f in features}
            for row in sources:
                actual = {f.view_key for f in features if row["id"] in f.canonical_ids}
                if not actual or actual != set(row["related_views"]):
                    raise InvalidValue("source ID mapping differs from feature scope")
            if {i for f in features for i in f.canonical_ids} - set(source_ids) != {"PLAN_67"}:
                raise InvalidValue("unknown supplemental canonical ID")
            if (
                sum(f.kind == "product_feature" for f in features) != 64
                or sum(f.kind == "enabler" for f in features) != 7
                or any(k not in by_view for r in sources for k in r["related_views"])
            ):
                raise InvalidValue("invalid product/enabler scope")
            _require_coverage(design.get("coverage"), features)
            return cls(tuple(features), source_ids)
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidValue("invalid PLAN71 scope documents") from exc


def _require_text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidValue("design row lacks a required contract field")
    return value


def _require_design_only(row: dict[str, Any]) -> None:
    """The design document describes scope; it cannot declare support or enablement."""
    if row["design_status"] != "specified_not_implemented" or row["engine"]["enabled"] is not False:
        raise InvalidValue("design must not claim implementation or enablement")
    patterns = row["runtime_patterns"]
    if not isinstance(patterns, list) or not patterns:
        raise InvalidValue("design row lacks an execution type")
    for field in (
        "evaluate_target",
        "input_contract",
        "authoritative_state",
        "completion_oracle",
        "application_change",
        "name",
    ):
        _require_text(row[field])
    for pattern in patterns:
        _require_text(pattern)


def _require_coverage(coverage: object, features: list[FeatureRegistration]) -> None:
    expected = {
        "feature_count": len(features),
        "product_count": sum(f.kind == "product_feature" for f in features),
        "enabler_count": sum(f.kind == "enabler" for f in features),
        "scenario_design_count": sum(len(f.slots) for f in features),
        "executed_scenario_count": 0,
    }
    if not isinstance(coverage, dict) or any(coverage.get(k) != v for k, v in expected.items()):
        raise InvalidValue("design coverage differs from the registered scope")


def load_feature_registry(design_path: Path, inventory_path: Path) -> FeatureRegistry:
    return FeatureRegistry.from_documents(
        json.loads(design_path.read_text(encoding="utf-8")),
        json.loads(inventory_path.read_text(encoding="utf-8")),
    )
