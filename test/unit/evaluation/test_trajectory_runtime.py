"""Production golden evaluation factory: trajectory-backed, opt-in, no model call.

PLAN70 D-20 left `golden_eval_runtime_factory` empty in the production worker because the
shadow executor needs a capability decision service that PLAN_44 Phase 3 removed. The
trajectory runtime evaluates candidate shadow runs that already finished, through the existing
`PostgresCandidateTrajectoryResolver`, and is switched on by one flag shared by the API
(`golden_runner_available`) and the worker (`golden_eval_runtime_factory`).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
import src.infrastructure.evaluation.trajectory_runtime as trajectory_runtime
from src.infrastructure.composition import runtime as composition_runtime
from src.infrastructure.evaluation.golden_jobs import (
    PostgresCandidateTrajectoryResolver,
    PostgresGoldenEvalJobStore,
)
from src.infrastructure.evaluation.runtime_eval import PostgresGoldenEvalRunner


def _factory(monkeypatch, **overrides):
    captured = {}

    class _Worker:
        def __init__(self, **kwargs) -> None:
            captured["worker"] = kwargs

        def run_next(self, **kwargs):
            captured["run_next"] = kwargs
            return None

    monkeypatch.setattr(trajectory_runtime, "PostgresGoldenEvalWorker", _Worker)
    connect = lambda: None  # noqa: E731 - never called by construction
    factory = trajectory_runtime.build_trajectory_golden_eval_runtime_factory(
        conn_factory=connect,
        trajectory_store=object(),
        evaluator_version=overrides.get("evaluator_version", "trajectory-grader:v7"),
        max_cases=overrides.get("max_cases", 7),
    )
    return factory, captured, connect


def test_factory_builds_a_tenant_bound_worker_over_the_existing_server_parts(monkeypatch):
    factory, captured, connect = _factory(monkeypatch)
    runtime = factory("tenant-a")
    worker = captured["worker"]
    assert isinstance(worker["jobs"], PostgresGoldenEvalJobStore)
    assert worker["jobs"].evaluator_version == "trajectory-grader:v7"
    assert worker["jobs"].max_cases == 7
    assert isinstance(worker["runner"], PostgresGoldenEvalRunner)
    assert isinstance(worker["execute_case"], PostgresCandidateTrajectoryResolver)
    assert worker["execute_case"].conn_factory is connect
    assert runtime.tenant_id == "tenant-a"


def test_runtime_passes_only_its_own_tenant_and_validates_worker_id(monkeypatch):
    factory, captured, _ = _factory(monkeypatch)
    runtime = factory("tenant-a")
    with pytest.raises(ValueError, match="worker_id"):
        runtime.run_next(worker_id=" ")
    assert runtime.run_next(worker_id="tick:golden:1") is None
    assert captured["run_next"]["tenant_id"] == "tenant-a"
    assert captured["run_next"]["worker_id"] == "tick:golden:1"
    runtime.close()


def test_blank_tenant_is_refused(monkeypatch):
    factory, _, _ = _factory(monkeypatch)
    with pytest.raises(ValueError, match="tenant_id"):
        factory("  ")


def test_trajectory_runtime_never_imports_a_model_gateway_checkpointer_or_agent_framework():
    tree = ast.parse(Path(trajectory_runtime.__file__).read_text(encoding="utf-8"))
    imported = {
        (n.module or "") if isinstance(n, ast.ImportFrom) else a.name
        for n in ast.walk(tree)
        if isinstance(n, ast.Import | ast.ImportFrom)
        for a in (n.names if isinstance(n, ast.Import) else [n])
    }
    for module in imported:
        for forbidden in ("model", "checkpoint", "langchain", "langgraph", "shadow_runtime"):
            assert forbidden not in module, module


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, False),
        ("", False),
        ("0", False),
        ("false", False),
        ("OFF", False),
        ("1", True),
        ("true", True),
        ("On", True),
    ],
)
def test_runtime_flag_is_off_by_default_and_parses_explicit_values(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("GOLDEN_EVAL_RUNTIME_ENABLED", raising=False)
    else:
        monkeypatch.setenv("GOLDEN_EVAL_RUNTIME_ENABLED", raw)
    assert composition_runtime.golden_eval_runtime_enabled() is expected


def test_runtime_flag_typo_fails_loudly_instead_of_silently_disabling(monkeypatch):
    monkeypatch.setenv("GOLDEN_EVAL_RUNTIME_ENABLED", "yes please")
    with pytest.raises(ValueError, match="GOLDEN_EVAL_RUNTIME_ENABLED"):
        composition_runtime.golden_eval_runtime_enabled()


@pytest.mark.parametrize("flag,expected", [(None, False), ("true", True)])
def test_eval_promotion_service_accepts_golden_jobs_only_with_the_same_flag(
    monkeypatch, flag, expected
):
    if flag is None:
        monkeypatch.delenv("GOLDEN_EVAL_RUNTIME_ENABLED", raising=False)
    else:
        monkeypatch.setenv("GOLDEN_EVAL_RUNTIME_ENABLED", flag)
    monkeypatch.setattr(composition_runtime.config, "state_db_dsn", lambda: "postgresql://x/y")
    monkeypatch.setattr(composition_runtime.config, "_conn_factory", lambda _dsn: lambda: None)
    monkeypatch.setattr(composition_runtime.parts, "build_runtime_artifact_resolver", lambda: None)
    service = composition_runtime.build_eval_promotion_service(artifact_resolver=None)
    assert service is not None
    assert service._golden_runner_available is expected
