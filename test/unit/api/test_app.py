from collections.abc import Sequence

import src.infrastructure.api.main as api_main
from fastapi.testclient import TestClient
from src.infrastructure.api.main import create_app
from src.infrastructure.deploy.contracts import DependencyStatus


def test_healthz_is_liveness_only():
    client = TestClient(create_app())

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["checked"] == []


def test_readyz_ready_when_no_failed_dependencies():
    client = TestClient(create_app(readiness_probe=lambda: []))

    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_readyz_503_when_dependency_unhealthy():
    def probe() -> Sequence[DependencyStatus]:
        return [
            DependencyStatus("supabase", True),
            DependencyStatus("checkpointer", False),
        ]

    client = TestClient(create_app(readiness_probe=probe))

    response = client.get("/readyz")

    assert response.status_code == 503
    assert "checkpointer" in response.json()["failed"]


def test_readyz_authenticates_before_running_dependency_probes():
    calls = 0

    def probe() -> Sequence[DependencyStatus]:
        nonlocal calls
        calls += 1
        return []

    client = TestClient(create_app(readiness_probe=probe, tick_secret="ready-secret"))

    assert client.get("/readyz").status_code == 401
    assert calls == 0
    assert (
        client.get(
            "/readyz", headers={"Authorization": "Bearer ready-secret"}
        ).status_code
        == 200
    )
    assert calls == 1


def test_tick_runs_when_runner_configured():
    report = {
        "tenants": 1,
        "advanced": ["r1"],
        "completed": ["r1"],
        "dispatched": 0,
        "golden_eval_outcomes": [
            {
                "tenant_id": "tenant-a",
                "job_id": "job-1",
                "status": "completed",
                "eval_run_id": "eval-1",
            }
        ],
        "golden_eval_errors": [],
    }
    client = TestClient(create_app(readiness_probe=lambda: [], tick_runner=lambda: report))

    response = client.post("/tick")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["completed"] == ["r1"]
    assert response.json()["golden_eval_outcomes"][0]["eval_run_id"] == "eval-1"


def test_tick_500_when_runner_reports_errors():
    report = {
        "tenants": 2,
        "advanced": [],
        "completed": [],
        "dispatched": 0,
        "errors": ["tenant-a"],
    }
    client = TestClient(create_app(readiness_probe=lambda: [], tick_runner=lambda: report))

    response = client.post("/tick")

    assert response.status_code == 500
    assert response.json()["status"] == "tick_errors"
    assert response.json()["errors"] == ["tenant-a"]


def test_tick_503_when_draining():
    """SIGTERM drain 중에는 새 tick claim 거부(graceful drain, PLAN_34 §3.5)."""
    client = TestClient(
        create_app(readiness_probe=lambda: [], tick_runner=lambda: {"advanced": []})
    )
    client.app.state.accepting_traffic = False

    response = client.post("/tick")

    assert response.status_code == 503
    assert response.json()["status"] == "draining"


def test_tick_503_when_not_configured(monkeypatch):
    """tick_runner 미설정(DB 없음)이면 503 not_configured."""
    monkeypatch.setattr(api_main, "build_tick_runtime", lambda **_kwargs: None)
    client = TestClient(create_app(readiness_probe=lambda: []))

    response = client.post("/tick")

    assert response.status_code == 503
    assert response.json()["status"] == "tick_not_configured"


def test_app_reuses_the_active_mcp_and_sandbox_runtimes_for_tick(monkeypatch):
    mcp_runtime = object()
    sandbox_runtime = object()
    artifact_resolver = object()
    seen: list[dict[str, object]] = []
    run_service_seen: list[dict[str, object]] = []
    eval_service_seen: list[dict[str, object]] = []
    monkeypatch.setattr(
        api_main, "build_secure_mcp_runtime_from_env", lambda: mcp_runtime
    )
    monkeypatch.setattr(
        api_main, "build_remote_sandbox_from_env", lambda: sandbox_runtime
    )
    monkeypatch.setattr(
        api_main,
        "build_tick_runtime",
        lambda **kwargs: seen.append(kwargs) or (lambda: {"errors": []}),
    )
    monkeypatch.setattr(
        api_main,
        "build_agent_run_service",
        lambda **kwargs: run_service_seen.append(kwargs) or None,
    )
    monkeypatch.setattr(
        api_main,
        "build_eval_promotion_service",
        lambda **kwargs: eval_service_seen.append(kwargs) or None,
    )

    app = create_app(
        readiness_probe=lambda: [],
        runtime_artifact_resolver=artifact_resolver,  # type: ignore[arg-type]
    )

    assert app.state.mcp_runtime is mcp_runtime
    assert app.state.sandbox_runtime is sandbox_runtime
    assert app.state.runtime_artifact_resolver is artifact_resolver
    assert seen == [
        {
            "mcp_runtime": mcp_runtime,
            "sandbox_runtime": sandbox_runtime,
            "trace_exporter": app.state.trace_exporter,
            "artifact_resolver": artifact_resolver,
        }
    ]
    assert run_service_seen == [
        {"mcp_runtime": mcp_runtime, "artifact_resolver": artifact_resolver}
    ]
    assert eval_service_seen == [
        {"artifact_resolver": artifact_resolver, "mcp_runtime": mcp_runtime}
    ]


def test_readyz_uses_the_active_authenticated_m6_probes(monkeypatch):
    calls: list[str] = []

    class _Live:
        def mcp_ready(self) -> bool:
            calls.append("mcp")
            return True

        def sandbox_ready(self) -> bool:
            calls.append("sandbox")
            return True

        def outbox_ready(self) -> bool:
            calls.append("outbox")
            return True

    monkeypatch.setattr(
        api_main,
        "build_runtime_live_dependency_probes",
        lambda **_kwargs: _Live(),
    )

    def _readiness(**kwargs):
        return lambda: [
            DependencyStatus("mcp_runtime", kwargs["mcp_runtime_configured"]()),
            DependencyStatus("sandbox_runtime", kwargs["sandbox_runtime_configured"]()),
            DependencyStatus("outbox_dispatcher", kwargs["outbox_dispatcher_configured"]()),
        ]

    monkeypatch.setattr(api_main, "build_readiness_probe", _readiness)
    app = create_app(
        mcp_runtime=object(),
        sandbox_runtime=object(),
        runtime_artifact_resolver=object(),  # type: ignore[arg-type]
        tick_runner=lambda: {},
    )

    response = TestClient(app).get("/readyz")

    assert response.status_code == 200
    assert response.json()["checked"] == [
        "mcp_runtime",
        "sandbox_runtime",
        "outbox_dispatcher",
    ]
    assert calls == ["mcp", "sandbox", "outbox"]


def test_drain_flushes_and_shuts_down_traces():
    """SIGTERM drain = accepting_traffic=False + trace span drain (PLAN_38 otel-flush)."""
    calls = {"flush": 0, "shutdown": 0}

    class _SpyExporter:
        def force_flush(self, timeout_millis: int = 5000) -> bool:
            calls["flush"] += 1
            return True

        def shutdown(self) -> None:
            calls["shutdown"] += 1

    app = create_app(
        readiness_probe=lambda: [], tick_runner=lambda: {}, trace_exporter=_SpyExporter()
    )
    app.state._drain()  # SIGTERM 콜백 직접 호출

    assert app.state.accepting_traffic is False
    assert calls["flush"] == 1  # span 버퍼 drain
    assert calls["shutdown"] == 1


def test_drain_is_exception_safe(monkeypatch):
    """trace exporter flush가 실패해도 drain은 종료를 막지 않는다."""
    class _BoomExporter:
        def force_flush(self, timeout_millis: int = 5000) -> bool:
            raise RuntimeError("flush down")

        def shutdown(self) -> None:
            raise RuntimeError("shutdown down")

    app = create_app(
        readiness_probe=lambda: [], tick_runner=lambda: {}, trace_exporter=_BoomExporter()
    )
    app.state._drain()  # 예외가 전파되면 안 됨
    assert app.state.accepting_traffic is False
