"""Readiness manifest drift checks for PLAN_06/28/29/34."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest
from scripts.checks.check_readiness_manifest import only_external_approvals_pending

pytestmark = [pytest.mark.readiness]

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "test" / "readiness" / "readiness_manifest.json"

REQUIRED_FIELDS = {
    "test_id",
    "marker",
    "source_plan",
    "w12_requirement",
    "owner",
    "active_now",
    "blocking",
    "command",
    "implementation_state",
    "awaiting_impl_source",
    "collected_by_readiness",
    "last_result",
    "release_claim_allowed",
}

REQUIRED_REQUIREMENTS = {
    "production_readiness_gate",
    "runbooks_minimal",
    "quality_readiness",
    "slo_readiness",
    "trace_schema",
    "trace_redaction",
    "metric_dimensions",
    "cost_budget",
    "eval_sampling_retention",
    "agent_trace_spans",
    "model_gateway_privacy",
    "connector_credentials_no_trace",
    "tenant_trace_isolation",
    "tool_gateway_policy",
    "online_eval_automation",
    "triage_inbox_routing",
    "automation_unattended_guardrails",
    "health_liveness_no_dependency",
    "readiness_reflects_dependencies",
    "graceful_drain_no_inflight_loss",
    "tick_idempotent_claim",
    "checkpoint_schema_rollback_compatible",
    "secret_not_baked_in_image",
    "service_role_path_isolated",
}


def _entries() -> list[dict[str, Any]]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _split_test_id(test_id: str) -> tuple[Path, str] | None:
    if test_id.startswith("planned/"):
        return None
    path, _, test_name = test_id.partition("::")
    return ROOT / path, test_name


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _has_readiness_marker(tree: ast.Module) -> bool:
    return any(
        isinstance(node, ast.Attribute) and node.attr == "readiness" for node in ast.walk(tree)
    )


def _module_has_readiness_marker(tree: ast.Module) -> bool:
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "pytestmark" for target in node.targets
        ):
            continue
        if any(
            isinstance(child, ast.Attribute) and child.attr == "readiness"
            for child in ast.walk(node.value)
        ):
            return True
    return False


def _has_test_function(tree: ast.Module, test_name: str) -> bool:
    return any(isinstance(node, ast.FunctionDef) and node.name == test_name for node in tree.body)


def _node_has_readiness_marker(node: ast.FunctionDef) -> bool:
    return any(
        isinstance(child, ast.Attribute) and child.attr == "readiness"
        for decorator in node.decorator_list
        for child in ast.walk(decorator)
    )


def _readiness_node_ids() -> set[str]:
    node_ids: set[str] = set()
    for path in (ROOT / "test").rglob("test_*.py"):
        rel_path = path.relative_to(ROOT).as_posix()
        if rel_path == "test/readiness/test_readiness_manifest.py":
            continue

        tree = _tree(path)
        module_ready = _module_has_readiness_marker(tree)
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                if module_ready or _node_has_readiness_marker(node):
                    node_ids.add(f"{rel_path}::{node.name}")
    return node_ids


def test_readiness_manifest_schema_and_required_entries():
    entries = _entries()
    assert entries
    assert {entry["w12_requirement"] for entry in entries} >= REQUIRED_REQUIREMENTS
    assert len({entry["test_id"] for entry in entries}) == len(entries)

    for entry in entries:
        assert set(entry) >= REQUIRED_FIELDS
        if entry["release_claim_allowed"]:
            assert entry["implementation_state"] == "passing"
            assert entry["collected_by_readiness"] is True
            assert entry["last_result"] == "passing"
        else:
            assert entry["implementation_state"] != "passing" or entry["blocking"] is False


def test_collected_readiness_entries_have_real_readiness_tests():
    for entry in _entries():
        if not entry["collected_by_readiness"]:
            continue

        split = _split_test_id(entry["test_id"])
        assert split is not None, entry["test_id"]
        path, test_name = split
        assert path.exists(), entry["test_id"]
        tree = _tree(path)
        assert _has_test_function(tree, test_name), entry["test_id"]
        assert _has_readiness_marker(tree), entry["test_id"]


def test_readiness_marker_collection_matches_manifest():
    expected = {entry["test_id"] for entry in _entries() if entry["collected_by_readiness"]}
    assert _readiness_node_ids() == expected


def test_unimplemented_blocking_entries_cannot_claim_release_ready():
    for entry in _entries():
        if entry["blocking"] and entry["implementation_state"] != "passing":
            assert entry["release_claim_allowed"] is False, entry["test_id"]


_BLOCKING_GAPS_TODAY = frozenset(
    {
        "lab01_calc_accuracy",
        "lab01_eligibility_exposure",
        "prod_assembly_from_reviewed_artifacts",
    }
)
"""지금 열려 있는 blocking 공백 — **셋**이다 (실측 2026-08-30).

앞의 둘은 독립 노무 전문가 Ed25519 서명 대기이고, 셋째는 `PAYMENT_GATEWAY_VENDOR`
결정 대기(T1)다.
"""


def test_todays_blocking_gaps_make_the_technical_ci_gate_red():
    """🔴 `backend-tests` 의 마지막 스텝은 **지금 빨갛다** — 그리고 그것이 설계다.

    ## 왜 이 센서가 필요한가 (실측 2026-08-30)

    CI `pytest` 잡의 4번째 스텝은
    `check_readiness_manifest.py --defer-external-approvals-to-production` 이다.
    그 지연 허용은 **정확히 LAB01 두 건일 때만** 참이다
    (`only_external_approvals_pending`, `test_technical_ci_defers_only_exact_
    external_lab_approvals` 가 그 좁음을 이미 고정한다). 그런데 `e199096`(08-29)이
    blocking `awaiting_impl` 항목을 **하나 더** 등재하면서 실패가 셋이 됐고,
    그 스텝은 `READINESS_FRESH_FAIL` 로 **exit 1** 이 된다.

    🔒 **실증**: 그 항목 하나만 뺀 매니페스트로 같은 명령을 돌리면
    `READINESS_TECHNICAL_PASS_EXTERNAL_APPROVAL_DEFERRED` · exit 0 이다.

    ⚠️ **아무도 몰랐던 이유**: GitHub Actions 분이 소진돼 CI 가 08-28 이후 실제로
    돌지 않았다. 그것을 알려 줄 게이트가 이미 죽어 있었다
    ([[red-gate-hides-defects]]).

    ## 이 센서가 하는 일

    **한다** — 그 사실을 **등재**한다. 상태가 바뀌면(벤더가 정해져 T1 이 GREEN 이 되거나,
    서명이 들어오거나) 이 테스트가 빨개지며 *"이제 CI 4단계가 초록일 수 있다"* 를 말한다.

    **하지 않는다** — 게이트를 넓히지 않는다. 지연 허용을 코드 공백까지 덮게 만들면
    **초록이 곧 미준비**가 된다. 그것은 출시 정책 판단이지 센서가 정할 일이 아니다.
    """
    gaps = {
        entry["w12_requirement"]
        for entry in _entries()
        if entry["blocking"] and entry["implementation_state"] != "passing"
    }
    assert gaps == set(_BLOCKING_GAPS_TODAY), (
        f"blocking 공백 집합이 바뀌었다: {sorted(gaps)}.\n"
        "`_BLOCKING_GAPS_TODAY` 를 갱신하고, CI `backend-tests` 의 4번째 스텝이 "
        "이제 초록일 수 있는지 다시 판단하라 — 그 스텝은 실패가 정확히 "
        "LAB01 둘일 때만 지연 허용된다."
    )
    assert not only_external_approvals_pending(
        {"ready": False, "failures": tuple(sorted(gaps)), "missing": ()}
    ), (
        "지연 허용이 지금 참이다 — 즉 CI 4단계가 초록이다. "
        "이 테스트의 전제가 뒤집혔으니 위 docstring 과 함께 갱신하라."
    )
