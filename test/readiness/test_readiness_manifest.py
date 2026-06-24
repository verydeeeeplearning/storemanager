"""Readiness manifest drift checks for PLAN_06/28/29/34."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest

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
            isinstance(target, ast.Name) and target.id == "pytestmark"
            for target in node.targets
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
    expected = {
        entry["test_id"] for entry in _entries() if entry["collected_by_readiness"]
    }
    assert _readiness_node_ids() == expected


def test_unimplemented_blocking_entries_cannot_claim_release_ready():
    for entry in _entries():
        if entry["blocking"] and entry["implementation_state"] != "passing":
            assert entry["release_claim_allowed"] is False, entry["test_id"]
