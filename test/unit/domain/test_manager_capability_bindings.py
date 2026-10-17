"""PLAN71 R2 (RM-03): 매니저가 지원하는 업무의 단일 대응표.

## 무엇을 확인하나

- 표는 기존 세 표(업무 경로, 접수 행동, 결과 사실)를 합친 것이고, 제품 기능 작업 번호와 커널 기능
  ID가 명시적으로 대응한다.
- 표가 지원하는 기능 목록과 도구 스키마, 정책 스키마, SQL 제약의 기능·행동 목록이 같다.
  한 곳에만 기능을 추가하고 다른 곳을 잊으면 시험이 실패한다.
- 표에 없는 기능은 지원하지 않음으로 거절된다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.domain.entities.manager_derived_task import (
    DerivedTaskRefusal,
    DerivedTaskRequest,
    decide_derived_task,
)
from src.domain.errors import InvalidValue
from src.domain.services import manager_capability_bindings as bindings_module
from src.domain.services.manager_capability_bindings import (
    MANAGER_CAPABILITY_BINDINGS,
    SUPPORTED_KERNEL_FEATURES,
    binding_for,
    delegation_action_for,
    kernel_feature_of,
)
from src.domain.services.manager_workload_catalog import (
    MANAGER_RESULT_FACTS,
    MANAGER_WORKLOAD_ROUTES,
)
from src.domain.services.standing_acceptance import (
    ACCEPT_ACTION_BY_FEATURE,
    STANDING_ACCEPTANCE_ACTIONS,
)
from src.infrastructure.agents.tools.manager_open_task import ManagerOpenTaskArguments
from src.infrastructure.agents.tools.manager_plan import StepRequestArgument

ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS = ROOT / "src/infrastructure/persistence/migrations"


def test_the_table_supports_exactly_the_kernel_features_the_manager_runs_today():
    assert SUPPORTED_KERNEL_FEATURES == {"F03", "F05", "F06", "F07"}
    assert set(MANAGER_CAPABILITY_BINDINGS) == SUPPORTED_KERNEL_FEATURES


@pytest.mark.parametrize("feature_id", ["F03", "F05", "F06", "F07"])
def test_each_binding_joins_the_existing_route_action_and_result_fact(feature_id):
    binding = binding_for(feature_id)
    route = MANAGER_WORKLOAD_ROUTES[feature_id]
    assert binding.capability_ref == route.business_capability_ref
    assert route.context_tool in binding.reader_tools
    assert binding.accept_action == ACCEPT_ACTION_BY_FEATURE[feature_id]
    assert binding.result_fact == MANAGER_RESULT_FACTS[feature_id]
    assert binding.effect == "read_only" and binding.product_feature_ids


def test_a_product_feature_maps_to_one_kernel_feature_and_back():
    seen: dict[str, str] = {}
    for kernel, binding in MANAGER_CAPABILITY_BINDINGS.items():
        for product in binding.product_feature_ids:
            assert product not in seen, "한 제품 기능이 두 커널 기능에 속한다"
            seen[product] = kernel
            assert kernel_feature_of(product) == kernel
    assert kernel_feature_of("P71-F001") is None and kernel_feature_of("nonsense") is None


def test_unsupported_features_have_no_binding_or_action():
    for feature_id in ("F01", "F08", "F10", "", "f03"):
        assert binding_for(feature_id) is None and delegation_action_for(feature_id) is None


def test_the_derived_task_decision_and_the_table_agree_on_what_is_supported():
    for feature_id in ("F01", "F02", "F04", "F08", "F09", "F10"):
        decision = decide_derived_task(
            DerivedTaskRequest(feature_id, "업무"),
            parent_source_type="morning_check",
            opened_in_run=0,
            opened_in_store_today=0,
            delegation=None,
        )
        assert decision.refusal is DerivedTaskRefusal.UNSUPPORTED_FEATURE
    for feature_id in SUPPORTED_KERNEL_FEATURES:
        decision = decide_derived_task(
            DerivedTaskRequest(feature_id, "업무"),
            parent_source_type="morning_check",
            opened_in_run=0,
            opened_in_store_today=0,
            delegation=None,
        )
        assert decision.refusal is DerivedTaskRefusal.NOT_DELEGATED


# ── 표와 다른 곳의 목록이 같다 ───────────────────────────────────────────────────────


def literal_values(model, field):
    annotation = model.model_fields[field].annotation
    return set(annotation.__args__)


def test_the_open_task_and_plan_tools_offer_exactly_the_supported_features():
    assert literal_values(ManagerOpenTaskArguments, "feature_id") == SUPPORTED_KERNEL_FEATURES
    assert literal_values(StepRequestArgument, "feature_id") == SUPPORTED_KERNEL_FEATURES


def sql_list_after(text: str, marker: str) -> set[str]:
    match = re.search(marker + r"\s*IN\s*\(([^)]*)\)", text)
    assert match, marker
    return set(re.findall(r"'([^']+)'", match.group(1)))


def test_the_derived_task_table_accepts_exactly_the_tables_delegation_actions():
    text = (MIGRATIONS / "0317_p71_manager_inventory_observation.sql").read_text(encoding="utf-8")
    assert sql_list_after(text, "delegation_action") == {
        item.action for item in STANDING_ACCEPTANCE_ACTIONS.values()
    }


def test_the_derived_task_table_accepts_exactly_the_supported_features():
    text = (MIGRATIONS / "0317_p71_manager_inventory_observation.sql").read_text(encoding="utf-8")
    assert sql_list_after(text, "feature_id") == SUPPORTED_KERNEL_FEATURES


# ── 어긋나면 import 때 실패한다 ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "target",
    [
        "MANAGER_RESULT_FACTS",
        "MANAGER_WORKLOAD_ROUTES",
        "STANDING_ACCEPTANCE_ACTIONS",
        "_PRODUCT_FEATURES",
    ],
)
def test_a_feature_missing_from_any_source_table_fails_loudly(monkeypatch, target):
    original = getattr(bindings_module, target)
    shrunk = {k: v for k, v in original.items() if k != "F06"}
    monkeypatch.setattr(bindings_module, target, shrunk)
    with pytest.raises(InvalidValue, match="disagree"):
        bindings_module._build()
