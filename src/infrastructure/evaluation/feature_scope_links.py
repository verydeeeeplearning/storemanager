"""Link the 71 registered views to the execution ledger and to the manager workload catalog.

Linking is a scope check. It never marks a view as supported or a scenario as executed:
support follows MANAGER_WORKLOAD_ROUTES alone, and execution follows ScenarioSlotLedger.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from src.domain.errors import InvalidValue
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES
from src.infrastructure.evaluation.feature_registry import FeatureRegistry

LedgerSection = Literal["feature_tasks", "enabler_coverage"]
# routed: every F-id of the view has a manager route. partial: only some do.
# unrouted: F-ids exist but none has a route. no_workload_id: the view names no F-id.
WorkloadRouteStatus = Literal["routed", "partial", "unrouted", "no_workload_id"]

_DESIGN_REF = "docs/design/adlc-engine-application-design-20261010.json#/feature_applications/"
_FEATURE_ID = re.compile(r"F\d\d")


@dataclass(frozen=True)
class FeatureLink:
    view_key: str
    ledger_section: LedgerSection
    task_id: str | None
    core_task_ids: tuple[str, ...]
    scenario_ids: tuple[str, ...]


def _require(condition: bool, view_key: str, reason: str) -> None:
    if not condition:
        raise InvalidValue(f"{view_key}: {reason}")


def _index(entries: object, name: str) -> dict[str, dict[str, Any]]:
    if not isinstance(entries, list):
        raise InvalidValue(f"ledger {name} must be a list")
    indexed: dict[str, dict[str, Any]] = {}
    for entry in entries:
        key = entry.get("view_key") if isinstance(entry, dict) else None
        if not isinstance(key, str) or key in indexed:
            raise InvalidValue(f"ledger {name} has a missing or duplicate view key")
        indexed[key] = entry
    return indexed


def link_execution_ledger(
    registry: FeatureRegistry, ledger: Mapping[str, Any]
) -> tuple[FeatureLink, ...]:
    """Return one link per registered view or raise on any gap, duplicate or drift."""
    try:
        products = _index(ledger["feature_tasks"], "feature_tasks")
        enablers = _index(ledger["enabler_coverage"], "enabler_coverage")
        core_ids = {task["task_id"] for task in ledger["core_tasks"]}
    except (KeyError, TypeError) as exc:
        raise InvalidValue("execution ledger lacks its task sections") from exc
    product_keys = {f.view_key for f in registry.features if f.kind == "product_feature"}
    enabler_keys = {f.view_key for f in registry.features if f.kind == "enabler"}
    if set(products) != product_keys or set(enablers) != enabler_keys:
        raise InvalidValue("ledger views differ from the registered 71 views")
    links = []
    for position, feature in enumerate(registry.features):
        key = feature.view_key
        slots = tuple(slot.case_id for slot in feature.slots)
        if feature.kind == "product_feature":
            entry = products[key]
            number = int(key.removeprefix("view-"))
            _require(entry.get("task_id") == f"P71-F{number:03}", key, "task id differs")
            _require(
                entry.get("design_ref") == f"{_DESIGN_REF}{position}", key, "design_ref differs"
            )
            _require(
                tuple(entry.get("canonical_ids", ())) == feature.canonical_ids,
                key,
                "canonical ids differ",
            )
            section: LedgerSection = "feature_tasks"
            task_id: str | None = entry["task_id"]
            core: tuple[str, ...] = ()
        else:
            entry = enablers[key]
            core = tuple(entry.get("task_ids", ()))
            _require(bool(core) and set(core) <= core_ids, key, "enabler core tasks differ")
            section, task_id = "enabler_coverage", None
        _require(entry.get("title") == feature.name, key, "title differs")
        _require(tuple(entry.get("scenario_ids", ())) == slots, key, "scenario ids differ")
        links.append(FeatureLink(key, section, task_id, core, slots))
    return tuple(links)


def workload_route_status(
    registry: FeatureRegistry,
    routes: Mapping[str, object] = MANAGER_WORKLOAD_ROUTES,
) -> Mapping[str, WorkloadRouteStatus]:
    """Derive route status from the catalog only; authored cases never change it."""
    status: dict[str, WorkloadRouteStatus] = {}
    for feature in registry.features:
        ids = {i for i in feature.canonical_ids if _FEATURE_ID.fullmatch(i)}
        if not ids:
            status[feature.view_key] = "no_workload_id"
        elif ids <= set(routes):
            status[feature.view_key] = "routed"
        elif ids & set(routes):
            status[feature.view_key] = "partial"
        else:
            status[feature.view_key] = "unrouted"
    return MappingProxyType(status)
