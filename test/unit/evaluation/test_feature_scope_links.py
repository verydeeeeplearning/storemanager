"""P71-C02: 71개 연결은 설계 JSON, 인벤토리, 실행 대장을 직접 읽어 대조합니다.

기대값은 손으로 옮긴 목록이 아니라 각 문서를 이 시험이 따로 읽어 만듭니다.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES
from src.infrastructure.evaluation.feature_registry import FeatureRegistry, load_feature_registry
from src.infrastructure.evaluation.feature_scope_links import (
    link_execution_ledger,
    workload_route_status,
)
from test.unit.evaluation.test_feature_evaluation import case

ROOT = Path(__file__).resolve().parents[3]
DESIGN = ROOT / "docs/design/adlc-engine-application-design-20261010.json"
INVENTORY = ROOT / "docs/design/adlc-engine-feature-inventory-20261010.json"
LEDGER = ROOT / "docs/release/plan71/implementation-status.json"
WORK_PACKAGES = ROOT / "docs/release/plan71/feature-work-packages.md"


def read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def registry() -> FeatureRegistry:
    return load_feature_registry(DESIGN, INVENTORY)


def test_all_71_views_link_to_the_execution_ledger_without_a_gap():
    design = read(DESIGN)["feature_applications"]
    links = link_execution_ledger(registry(), read(LEDGER))
    assert [link.view_key for link in links] == [row["view_key"] for row in design]
    assert len(links) == 71
    products = [link for link in links if link.ledger_section == "feature_tasks"]
    enablers = [link for link in links if link.ledger_section == "enabler_coverage"]
    assert (len(products), len(enablers)) == (64, 7)
    for number, link in enumerate(products, start=1):
        assert link.view_key == f"view-{number:03}"
        assert link.task_id == f"P71-F{number:03}"
    assert all(link.task_id is None and link.core_task_ids for link in enablers)
    slots = [slot for link in links for slot in link.scenario_ids]
    assert slots == [s["id"] for row in design for s in row["scenarios"]]
    assert len(set(slots)) == 142


def test_every_product_view_has_one_work_package_card_with_the_same_scope():
    design = {r["view_key"]: r for r in read(DESIGN)["feature_applications"]}
    text = WORK_PACKAGES.read_text(encoding="utf-8")
    for number in range(1, 65):
        key = f"view-{number:03}"
        cards = re.findall(rf"^### P71-F{number:03} · .*$", text, re.MULTILINE)
        assert len(cards) == 1, key
        card = text.split(cards[0], 1)[1].split("\n### ", 1)[0].split("\n## ", 1)[0]
        link_row = re.search(r"^\| 연결 \| (.*) \|$", card, re.MULTILINE)
        assert link_row is not None, key
        assert link_row.group(1) == f"{key} · 원문 " + ", ".join(design[key]["canonical_ids"])
    ledger = {t["view_key"]: t for t in read(LEDGER)["enabler_coverage"]}
    for key, entry in ledger.items():
        row = re.search(rf"^\| {key} [^|]*\| ([^|]*) \|", text, re.MULTILINE)
        assert row is not None, key
        assert row.group(1).split(", ") == entry["task_ids"], key


@pytest.mark.parametrize(
    "mutate",
    [
        lambda ledger: ledger["feature_tasks"].pop(),
        lambda ledger: ledger["feature_tasks"].append(copy.deepcopy(ledger["feature_tasks"][0])),
        lambda ledger: ledger["enabler_coverage"].pop(),
        lambda ledger: ledger["feature_tasks"][3].update(scenario_ids=["view-004.normal"]),
        lambda ledger: ledger["feature_tasks"][3].update(canonical_ids=["F01"]),
        lambda ledger: ledger["feature_tasks"][3].update(title="다른 제목"),
        lambda ledger: ledger["feature_tasks"][3].update(task_id="P71-F999"),
        lambda ledger: ledger["feature_tasks"][3].update(
            design_ref="docs/design/adlc-engine-application-design-20261010.json"
            "#/feature_applications/4"
        ),
        lambda ledger: ledger["enabler_coverage"][0].update(task_ids=["P71-C99"]),
        lambda ledger: ledger["enabler_coverage"][0].update(task_ids=[]),
        lambda ledger: ledger["enabler_coverage"][0].update(scenario_ids=["view-065.normal"]),
        lambda ledger: ledger["enabler_coverage"].append(
            {**ledger["enabler_coverage"][0], "view_key": "view-072"}
        ),
    ],
)
def test_ledger_gap_duplicate_or_drift_is_rejected(mutate):
    ledger = read(LEDGER)
    mutate(ledger)
    with pytest.raises(InvalidValue):
        link_execution_ledger(registry(), ledger)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda row: row.update(design_status="implemented"),
        lambda row: row["engine"].update(enabled=True),
        lambda row: row.update(completion_oracle=""),
        lambda row: row.update(authoritative_state=" "),
        lambda row: row.update(input_contract=""),
        lambda row: row.update(runtime_patterns=[]),
        lambda row: row.update(evaluate_target=None),
        lambda row: row.update(application_change=""),
    ],
)
def test_design_cannot_claim_support_or_omit_the_ap01_contract_fields(mutate):
    design, inventory = read(DESIGN), read(INVENTORY)
    mutate(design["feature_applications"][17])
    with pytest.raises(InvalidValue):
        FeatureRegistry.from_documents(design, inventory)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("executed_scenario_count", 1),
        ("scenario_design_count", 141),
        ("feature_count", 70),
    ],
)
def test_design_coverage_counts_must_match_the_registered_scope(field, value):
    design, inventory = read(DESIGN), read(INVENTORY)
    design["coverage"][field] = value
    with pytest.raises(InvalidValue):
        FeatureRegistry.from_documents(design, inventory)


def test_registry_cannot_be_given_execution_or_support_claims():
    catalog = registry()
    with pytest.raises(InvalidValue):
        FeatureRegistry(
            catalog.features, catalog.source_ids, executed_case_ids=("view-001.normal",)
        )
    with pytest.raises(InvalidValue):
        FeatureRegistry(catalog.features, catalog.source_ids, supported_workloads=("F07",))


def test_workload_route_status_follows_only_the_manager_catalog():
    catalog = registry()
    design = read(DESIGN)["feature_applications"]
    status = workload_route_status(catalog)
    assert list(status) == [row["view_key"] for row in design]
    supported = set(MANAGER_WORKLOAD_ROUTES)
    for row in design:
        ids = {i for i in row["canonical_ids"] if re.fullmatch(r"F\d\d", i)}
        expected = (
            "no_workload_id"
            if not ids
            else "routed"
            if ids <= supported
            else "partial"
            if ids & supported
            else "unrouted"
        )
        assert status[row["view_key"]] == expected, row["view_key"]
    assert {v for v in status.values() if v in {"routed", "partial"}} == {"routed", "partial"}
    assert status["view-032"] == "routed"
    assert status["view-033"] == "partial"


def test_authoring_or_naming_a_view_never_creates_workload_support():
    catalog = registry()
    before = workload_route_status(catalog)
    unsupported = replace(
        case(),
        case_id="view-035.normal",
        view_key="view-035",
        canonical_ids=catalog.feature("view-035").canonical_ids,
    )
    authored = catalog.with_authored_cases((unsupported,))
    assert workload_route_status(authored) == before
    assert before["view-035"] == "unrouted"
    assert set(MANAGER_WORKLOAD_ROUTES) == {"F03", "F05", "F06", "F07"}
