"""Source sensors for the feature evaluation path (PLAN71 P71-C05).

Prose such as "only the resolver builds verified runs" is not a guard. These scans fail when a
new caller appears. Each scan also asserts that its allowed site really exists, so a rename
cannot turn the sensor into a vacuous pass.
"""

from __future__ import annotations

import ast
from functools import lru_cache
from pathlib import Path

SRC = Path(__file__).resolve().parents[3] / "src"


@lru_cache(maxsize=1)
def _trees() -> tuple[tuple[str, ast.Module], ...]:
    return tuple(
        (path.relative_to(SRC).as_posix(), ast.parse(path.read_text(encoding="utf-8")))
        for path in sorted(SRC.rglob("*.py"))
    )


def _calls(name: str) -> list[tuple[str, int]]:
    """(relative path, line) of every call whose callee ends in ``name`` under src/."""

    found = []
    for path, tree in _trees():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            callee = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if callee == name:
                found.append((path, node.lineno))
    return found


def _definitions(name: str) -> list[str]:
    """Positive control: where the function is defined, so a rename cannot hide the gap."""

    return [
        path
        for path, tree in _trees()
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]


def test_verified_source_runs_are_built_only_from_server_facts():
    sites = {path for path, _ in _calls("VerifiedFeatureSourceRun")}
    assert sites == {"infrastructure/evaluation/feature_gate_bridge.py"}
    assert len(_calls("VerifiedFeatureSourceRun")) == 1


def test_mapping_is_reached_only_through_the_classifying_judgement():
    sites = {path for path, _ in _calls("from_verified_runs")}
    assert sites == {"infrastructure/evaluation/feature_promotion.py"}


def test_sdk_evaluate_is_called_only_by_the_local_adapter_and_never_uploads():
    calls = []
    for path, tree in _trees():
        imports_evaluate = any(
            isinstance(n, ast.ImportFrom)
            and (n.module or "").startswith("langsmith")
            and any(a.name in {"evaluate", "aevaluate"} for a in n.names)
            for n in ast.walk(tree)
        )
        if not imports_evaluate:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) in {
                "evaluate",
                "aevaluate",
            }:
                keywords = {k.arg: k.value for k in node.keywords}
                assert isinstance(keywords.get("upload_results"), ast.Constant)
                assert keywords["upload_results"].value is False
                assert "client" in keywords
                calls.append(path)
    assert calls == ["infrastructure/evaluation/sdk_feature_eval.py"]


def test_registered_gap_no_production_caller_reaches_the_feature_judgement_yet():
    """Registered gap (P71-C05). Turning this red means the path got wired.

    The SDK arm runner, the judgement and the gate bridge are finished and tested, but nothing
    in production composes them: no scenario executor produces isolated-application source runs
    (C06), no experiment is registered with a feature population ref, and nothing persists the
    judgement. When a caller appears, replace this sensor with one that pins the new call site
    and record the C06/C03 evidence in docs/release/plan71/implementation-status.json.
    """
    for name in (
        "run_arm_with_sdk",
        "judge_feature_promotion",
        "require_passing_feature_promotion",
    ):
        assert _calls(name) == [], f"{name} gained a production caller: {_calls(name)}"
    assert _definitions("run_arm_with_sdk") == ["infrastructure/evaluation/sdk_feature_eval.py"]
    assert _definitions("judge_feature_promotion") == [
        "infrastructure/evaluation/feature_promotion.py"
    ]
    assert _definitions("require_passing_feature_promotion") == [
        "infrastructure/evaluation/feature_gate_bridge.py"
    ]
