from __future__ import annotations

import pytest
import src.infrastructure.evaluation.tenant_runtime as tenant_runtime


def test_tenant_worker_builder_revalidates_artifact_before_shadow_execution(
    monkeypatch,
) -> None:
    captured = {}

    class _Artifacts:
        def __init__(self) -> None:
            self.calls = []

        def identity_available(self, capability, identity) -> bool:
            self.calls.append((capability, identity))
            return True

    class _Resolver:
        def __init__(self, **kwargs) -> None:
            captured["resolver"] = kwargs

    class _Executor:
        def __init__(self, **kwargs) -> None:
            captured["executor"] = kwargs
            self.closed = False

        def close(self) -> None:
            self.closed = True

    artifacts = _Artifacts()
    monkeypatch.setattr(tenant_runtime, "RunContextResolver", _Resolver)
    monkeypatch.setattr(
        tenant_runtime,
        "PostgresGoldenShadowCaseExecutor",
        _Executor,
    )

    runtime = tenant_runtime.build_tenant_golden_eval_runtime(
        tenant_id="tenant-a",
        conn_factory=lambda: None,
        policy_provider=object(),
        artifact_resolver=artifacts,  # type: ignore[arg-type]
        run_store=object(),
        capability_service=object(),
        sensor_resolver=lambda _capability: None,
        runtime_tracer=object(),
        checkpointer=object(),
        trajectory_store=object(),
    )

    available = captured["resolver"]["artifact_available"]
    identity = object()
    assert available("mon03", identity) is True
    assert artifacts.calls == [("mon03", identity)]
    assert captured["executor"]["ctx_resolver"] is not None
    with pytest.raises(ValueError, match="worker_id"):
        runtime.run_next(worker_id=" ")
    runtime.close()
    assert runtime.executor.closed is True  # type: ignore[attr-defined]
