import json
import logging
import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest
from src.infrastructure.composition import (
    _checkpointer_ready,
    _outer_run_timing_from_env,
    _postgres_reachable,
    _sandbox_runtime_configured,
    build_active_runtime_tracer,
    build_authorized_tick_dispatcher,
    build_eval_promotion_service,
    build_knowledge_retrieval,
    build_model_gateway,
    build_okf_adapter,
    build_okf_ingest_adapter,
    build_readiness_probe,
    build_remote_sandbox_from_env,
    build_runtime_artifact_resolver,
    build_runtime_model_gateway,
    build_runtime_tool_registry,
    build_secure_mcp_runtime_from_env,
    build_tick_auth_secret,
    build_tick_runtime,
)


def _set_runtime_artifact_manifest(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.infrastructure.runtime.executable_digest import current_executable_digest

    executable_digest = current_executable_digest()
    artifacts = []
    for capability in ("mon03", "exe01", "peo01", "peo02", "lab01"):
        artifacts.append(
            {
                "artifact_ref": f"{capability}-v1",
                "capability": capability,
                "graph_version": "graph-v1",
                "executable_digest": executable_digest,
                "prompt_version": "prompt-v1",
                "agent_version": "agent-v1",
                "model_name": "deepseek-chat",
                "tool_registry_version": "tools-v1",
                "model_policy_version": "model-policy-v1",
                "policy_version": "policy-v1",
                "okf_commit_sha": "okf-v1",
                "ruleset_version": "rules-v1",
            }
        )
    monkeypatch.setenv("SERVICE_VERSION", "sha-test")
    monkeypatch.setenv(
        "RUNTIME_ARTIFACT_MANIFEST_JSON",
        json.dumps(
            {
                "schema_version": 2,
                "deployment_id": "sha-test",
                "artifacts": artifacts,
            },
            separators=(",", ":"),
        ),
    )


def test_active_runtime_tracer_reuses_injected_exporter_for_sigterm_drain():
    exporter = object()
    tracer = build_active_runtime_tracer(
        lambda: None,
        run_store=object(),
        trace_exporter=exporter,
    )

    assert tracer._publisher._otel is exporter


def test_postgres_reachable_logs_warning_on_connect_failure(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    """connect 실패 시 무로그 흡수 금지 — WARNING 1건, dsn 비번 미노출 (PLAN_38 pg-reachable)."""
    import psycopg

    def _boom(*_a: object, **_k: object) -> object:
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(psycopg, "connect", _boom)
    with caplog.at_level(logging.WARNING):
        result = _postgres_reachable("postgresql://user:SECRETPW@badhost:5432/db")

    assert result is False
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) >= 1
    combined = " ".join(r.getMessage() for r in warnings)
    assert "SECRETPW" not in combined  # 비번/원문 dsn 미노출


def test_postgres_reachable_logs_on_import_error(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    """psycopg 미설치(ImportError) 분기도 구분되는 WARNING 후 False (PLAN_38 pg-reachable)."""
    monkeypatch.setitem(sys.modules, "psycopg", None)  # import psycopg -> ImportError
    with caplog.at_level(logging.WARNING):
        result = _postgres_reachable("postgresql://u:p@h/db")

    assert result is False
    assert any(r.levelno == logging.WARNING for r in caplog.records)


@pytest.fixture
def _clear_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STOREOS_APP_DSN", raising=False)
    monkeypatch.delenv("KP_DATABASE_URL", raising=False)
    monkeypatch.delenv("KP_APP_DATABASE_URL", raising=False)


def test_probe_empty_when_no_state_db_configured(_clear_dsn: None):
    probe = build_readiness_probe(reachable=lambda _dsn: True)

    assert list(probe()) == []


def test_prod_probe_reports_state_db_unhealthy_when_missing(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("APP_ENV", "prod")
    probe = build_readiness_probe(reachable=lambda _dsn: True)

    deps = list(probe())
    by_name = {dep.name: dep.healthy for dep in deps}

    assert by_name == {
        "state_db": False,
        "checkpointer": False,
        "tenant_catalog": False,
        "outbox_dispatcher": False,
        "model_gateway": False,
        "knowledge_plane_reader": False,
        "embedding_gateway": False,
        "runtime_registry": False,
        "trace_sink": False,
        "mcp_runtime": False,
        "sandbox_runtime": False,
    }


def test_prod_probe_reports_all_runtime_dependencies(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("DATABASE_URL", "postgresql://app/db")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("KP_APP_DATABASE_URL", "postgresql://reader/kp")
    monkeypatch.setenv("TICK_OUTBOX_DISPATCHER", "http")
    monkeypatch.setenv("OUTBOX_DISPATCH_ENDPOINT", "https://relay.internal")
    monkeypatch.setenv("OUTBOX_DISPATCH_HMAC_KEY", "!" * 32)
    probe = build_readiness_probe(
        reachable=lambda _dsn: True,
        checkpointer_ready=lambda: True,
        admin_tenant_listing_ready=lambda: True,
        outbox_dispatcher_configured=lambda: True,
        runtime_registry_ready=lambda: True,
        trace_sink_configured=lambda: True,
        mcp_runtime_configured=lambda: True,
        sandbox_runtime_configured=lambda: True,
    )

    by_name = {dep.name: dep.healthy for dep in probe()}

    assert by_name == {
        "state_db": True,
        "checkpointer": True,
        "tenant_catalog": True,
        "outbox_dispatcher": True,
        "model_gateway": True,
        "knowledge_plane_reader": True,
        "embedding_gateway": True,
        "runtime_registry": True,
        "trace_sink": True,
        "mcp_runtime": True,
        "sandbox_runtime": True,
    }


def test_checkpointer_ready_rejects_missing_schema(monkeypatch: pytest.MonkeyPatch):
    import src.infrastructure.runtime.checkpointer as cp

    class _Conn:
        closed = False

        def close(self) -> None:
            self.closed = True

    class _Saver:
        def __init__(self) -> None:
            self.conn = _Conn()

    saver = _Saver()
    monkeypatch.setattr(cp, "build_graph_checkpointer", lambda *_a, **_k: saver)
    monkeypatch.setattr(cp, "checkpoint_schema_ready", lambda _conn: False)

    assert _checkpointer_ready("postgresql://app/db") is False
    assert saver.conn.closed is True


def test_probe_reports_state_db_healthy_when_reachable(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DATABASE_URL", "postgresql://x/y")
    probe = build_readiness_probe(reachable=lambda _dsn: True)

    deps = list(probe())

    assert len(deps) == 1
    assert deps[0].name == "state_db"
    assert deps[0].healthy is True


def test_probe_reports_state_db_unhealthy_when_unreachable(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DATABASE_URL", "postgresql://x/y")
    probe = build_readiness_probe(reachable=lambda _dsn: False)

    deps = list(probe())

    assert deps[0].name == "state_db"
    assert deps[0].healthy is False


def test_prod_requires_tick_shared_secret(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv("TICK_SHARED_SECRET", raising=False)

    with pytest.raises(RuntimeError, match="TICK_SHARED_SECRET"):
        build_tick_auth_secret()


def test_prod_tick_runtime_does_not_receive_admin_dsn(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("DATABASE_URL", "postgresql://app/db")
    monkeypatch.delenv("STOREOS_ADMIN_DSN", raising=False)
    _set_runtime_artifact_manifest(monkeypatch)

    runtime = build_tick_runtime(
        app_factory=lambda: None,
        driver=lambda *_args: None,
        dispatcher=lambda _ref: "ok",
    )

    assert runtime is not None


def test_prod_tick_runtime_requires_dispatcher(_clear_dsn: None, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("DATABASE_URL", "postgresql://app/db")

    with pytest.raises(RuntimeError, match="dispatcher"):
        build_tick_runtime(driver=lambda **_kwargs: None)


def test_prod_tick_runtime_reports_empty_tenant_enumeration(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("APP_ENV", "prod")
    _set_runtime_artifact_manifest(monkeypatch)
    monkeypatch.setattr(
        "src.infrastructure.composition.config._list_tenant_ids",
        lambda _admin_factory: [],
    )
    runner = build_tick_runtime(
        app_factory=lambda: None,
        admin_factory=lambda: None,
        driver=lambda **_kwargs: None,
        dispatcher=lambda _ref: "ok",
    )

    assert runner is not None
    report = runner()

    assert report["tenants"] == 0
    assert report["errors"] == ["__tenant_enumeration_empty__"]


def test_deep_agent_windows_must_fit_tick_timeout(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DEEP_AGENT_DRAIN_BUDGET_SECONDS", "300")
    monkeypatch.setenv("DEEP_AGENT_JOB_TIMEOUT_SECONDS", "240")
    monkeypatch.setenv("DEEP_AGENT_MODEL_TIMEOUT_SECONDS", "60")
    monkeypatch.setenv("DEEP_AGENT_MODEL_MAX_RETRIES", "0")
    monkeypatch.setenv("DEEP_AGENT_LEASE_SECONDS", "120")
    monkeypatch.setenv("TICK_REQUEST_TIMEOUT_SECONDS", "600")

    with pytest.raises(RuntimeError, match="exceed the /tick request timeout"):
        build_tick_runtime(
            app_factory=lambda: None,
            admin_factory=lambda: None,
            driver=lambda *_args: None,
            dispatcher=lambda ref: ref,
            deep_agent_runtime=object(),
        )


def test_deep_agent_lease_must_cover_provider_window(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DEEP_AGENT_MODEL_TIMEOUT_SECONDS", "60")
    monkeypatch.setenv("DEEP_AGENT_MODEL_MAX_RETRIES", "0")
    monkeypatch.setenv("DEEP_AGENT_LEASE_SECONDS", "60")

    with pytest.raises(RuntimeError, match="lease must cover"):
        build_tick_runtime(
            app_factory=lambda: None,
            admin_factory=lambda: None,
            driver=lambda *_args: None,
            dispatcher=lambda ref: ref,
            deep_agent_runtime=object(),
        )


def test_outer_run_timing_defaults_fit_lease_and_cloud_run_timeout(
    monkeypatch: pytest.MonkeyPatch,
):
    for name in (
        "DEEPSEEK_TIMEOUT_S",
        "DEEPSEEK_MAX_RETRIES",
        "INNER_AGENT_MAX_TURNS",
        "OUTER_RUN_LEASE_SECONDS",
        "OUTER_RUN_LEASE_HEARTBEAT_SECONDS",
        "TICK_LIVE_RUNS_PER_REQUEST",
        "TICK_REQUEST_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)

    timing = _outer_run_timing_from_env()

    assert timing.deepseek_timeout_seconds == 60
    assert timing.deepseek_max_retries == 1
    assert timing.run_window_seconds == pytest.approx(480.8)
    assert timing.lease_seconds == 600
    assert timing.heartbeat_seconds == 60
    assert timing.tick_timeout_seconds == 900
    assert timing.live_runs_per_request == 1


def test_outer_run_lease_must_cover_all_inner_provider_attempts(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("DEEPSEEK_TIMEOUT_S", "120")
    monkeypatch.setenv("DEEPSEEK_MAX_RETRIES", "2")
    monkeypatch.setenv("INNER_AGENT_MAX_TURNS", "4")
    monkeypatch.setenv("OUTER_RUN_LEASE_SECONDS", "600")

    with pytest.raises(RuntimeError, match="must cover INNER_AGENT_MAX_TURNS"):
        _outer_run_timing_from_env()


def test_outer_run_heartbeat_must_leave_renewal_margin(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("OUTER_RUN_LEASE_SECONDS", "600")
    monkeypatch.setenv("OUTER_RUN_LEASE_HEARTBEAT_SECONDS", "301")

    with pytest.raises(RuntimeError, match="at most half"):
        _outer_run_timing_from_env()


def test_tick_timeout_must_cover_configured_live_run_windows(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("TICK_REQUEST_TIMEOUT_SECONDS", "500")

    with pytest.raises(RuntimeError, match="cover all live run windows"):
        _outer_run_timing_from_env()


def test_prod_model_gateway_requires_nvidia_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="DEEPSEEK_API_KEY"):
        build_model_gateway()


def test_prod_requires_explicit_mcp_and_remote_sandbox(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv("MCP_ENABLED", raising=False)
    monkeypatch.delenv("SANDBOX_ENABLED", raising=False)

    with pytest.raises(RuntimeError, match="MCP_ENABLED"):
        build_secure_mcp_runtime_from_env()
    with pytest.raises(RuntimeError, match="SANDBOX_ENABLED"):
        build_remote_sandbox_from_env()


def test_sandbox_readiness_requires_profiles_within_reviewed_allowlists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SANDBOX_ENABLED", "true")
    monkeypatch.setenv("SANDBOX_CONTROL_ENDPOINT", "https://sandbox.internal")
    monkeypatch.setenv("SANDBOX_CONTROL_CREDENTIAL_REF", "cred://sandbox/control")
    monkeypatch.setenv("STOREOS_SCOPED_CREDENTIALS_JSON", '{"tenant-a": {}}')
    monkeypatch.setenv("SANDBOX_ALLOWED_NETWORK_HOSTS_JSON", '["api.example"]')
    monkeypatch.setenv("SANDBOX_ALLOWED_SECRET_REFS_JSON", '["cred://tool"]')
    monkeypatch.setenv(
        "SANDBOX_EXECUTION_PROFILES_JSON",
        '{"reviewed":{"image_ref":"registry.example/runner@sha256:'
        + "a" * 64
        + '","allowed_capabilities":["mon03"],'
        '"network_allowlist":["api.example"],"credential_refs":["cred://tool"],'
        '"limits":{"cpu_millis":1000,"memory_mb":512,"max_processes":8,'
        '"timeout_ms":10000,"max_output_bytes":65536,'
        '"max_artifact_bytes":1048576}}}',
    )

    assert _sandbox_runtime_configured() is True

    monkeypatch.setenv(
        "SANDBOX_EXECUTION_PROFILES_JSON",
        '{"reviewed":{"image_ref":"registry.example/runner@sha256:'
        + "a" * 64
        + '","allowed_capabilities":["mon03"],'
        '"network_allowlist":["attacker.example"],"credential_refs":[],'
        '"limits":{"cpu_millis":1000,"memory_mb":512,"max_processes":8,'
        '"timeout_ms":10000,"max_output_bytes":65536,'
        '"max_artifact_bytes":1048576}}}',
    )
    assert _sandbox_runtime_configured() is False


def test_authorized_tick_dispatcher_owns_the_composed_sandbox_executor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.infrastructure.outbox.authorized_dispatcher import AuthorizedOutboxDispatcher

    sandbox_runtime = object()
    _set_runtime_artifact_manifest(monkeypatch)
    artifacts = build_runtime_artifact_resolver(required=True)
    assert artifacts is not None
    monkeypatch.setenv("TOOL_RECEIPT_HMAC_KEY", "!" * 32)
    monkeypatch.setenv(
        "SANDBOX_EXECUTION_PROFILES_JSON",
        '{"python-readonly":{"image_ref":"registry.example/runner@sha256:'
        + "a" * 64
        + '","allowed_capabilities":["mon03"],"network_allowlist":[],'
        '"credential_refs":[],"limits":{"cpu_millis":1000,"memory_mb":512,'
        '"max_processes":8,"timeout_ms":10000,"max_output_bytes":65536,'
        '"max_artifact_bytes":1048576}}}',
    )

    mcp_gateway = object()
    mcp_runtime = SimpleNamespace(
        gateway=mcp_gateway,
        manifest=SimpleNamespace(
            servers=(SimpleNamespace(tools=(SimpleNamespace(exposed_name="reviewed_mcp_notify"),)),)
        ),
    )
    dispatcher = build_authorized_tick_dispatcher(
        lambda: None,
        fallback=lambda *_args: "delivery:fallback",
        sandbox_runtime=sandbox_runtime,
        mcp_runtime=mcp_runtime,
        artifact_resolver=artifacts,
    )

    assert isinstance(dispatcher, AuthorizedOutboxDispatcher)
    assert dispatcher.sandbox_executor.sandbox is sandbox_runtime
    assert dispatcher.sandbox_executor.gateway is dispatcher.gateway
    assert dispatcher.mcp_executor.runtime is mcp_runtime
    assert dispatcher.mcp_gateway is mcp_gateway
    assert dispatcher.loader.artifact_resolver is artifacts


def test_runtime_artifact_resolver_is_revision_bound_and_prod_required(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv("RUNTIME_ARTIFACT_MANIFEST_JSON", raising=False)
    with pytest.raises(RuntimeError, match="RUNTIME_ARTIFACT_MANIFEST_JSON"):
        build_runtime_artifact_resolver()

    _set_runtime_artifact_manifest(monkeypatch)
    resolver = build_runtime_artifact_resolver()
    assert resolver is not None
    assert resolver.manifest.deployment_id == "sha-test"

    monkeypatch.setenv("SERVICE_VERSION", "sha-other")
    with pytest.raises(RuntimeError, match="invalid for this revision"):
        build_runtime_artifact_resolver()


def test_eval_curation_uses_active_sensor_and_shared_artifact_resolver(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://app:app@localhost/storeos")
    monkeypatch.setenv("GOLDEN_EVAL_MAX_CASES", "7")
    _set_runtime_artifact_manifest(monkeypatch)
    artifacts = build_runtime_artifact_resolver(required=True)
    assert artifacts is not None

    service = build_eval_promotion_service(artifact_resolver=artifacts)

    assert service is not None
    assert service._artifacts is artifacts
    curator = service._golden_case_curator
    assert curator is not None
    assert curator._artifacts is artifacts
    assert curator._sensors("mon03") is not None
    assert curator._cases._max_cases == 7
    assert service._eval_jobs.max_cases == 7


def test_model_gateway_state_factory_uses_postgres_budget_ledger(
    monkeypatch: pytest.MonkeyPatch,
):
    from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger

    monkeypatch.setenv("APP_ENV", "dev")

    gateway = build_model_gateway(lambda: None)

    assert isinstance(gateway.budget_ledger, PostgresModelBudgetLedger)


def test_runtime_model_gateway_uses_deployment_model_allowlist(
    monkeypatch: pytest.MonkeyPatch,
):
    from src.infrastructure.model.routing_gateway import FrozenModelGatewayRouter

    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DEEPSEEK_MODEL", "model-a")
    monkeypatch.setenv("DEEPSEEK_ALLOWED_MODELS", "model-a,model-b")

    gateway = build_runtime_model_gateway(lambda: None)

    assert isinstance(gateway, FrozenModelGatewayRouter)
    assert gateway.allowed_text_models == frozenset({"model-a", "model-b"})


def test_runtime_model_gateway_rejects_missing_default_model(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DEEPSEEK_MODEL", "model-a")
    monkeypatch.setenv("DEEPSEEK_ALLOWED_MODELS", "model-b")

    with pytest.raises(RuntimeError, match="DEEPSEEK_MODEL"):
        build_runtime_model_gateway(lambda: None)


def test_runtime_tool_registry_combines_reviewed_mcp_and_rejects_name_collisions() -> None:
    from types import SimpleNamespace

    from src.domain.interfaces.ports import ActionRiskTier, ToolSpec

    remote_spec = ToolSpec(
        name="mcp_lookup",
        category="read",
        action_risk_tier=ActionRiskTier.R1,
        args_schema_ref="schema:mcp_lookup",
        input_schema_hash="a" * 64,
        sanitizer_policy_ref="sanitize:default",
        allowed_capabilities=("mon03",),
    )

    class RemoteRegistry:
        def resolve(self, name: str, capability: str):
            if name != remote_spec.name:
                return None
            if capability and capability not in remote_spec.allowed_capabilities:
                return None
            return remote_spec

    def runtime(exposed_name: str):
        return SimpleNamespace(
            manifest=SimpleNamespace(
                servers=(SimpleNamespace(tools=(SimpleNamespace(exposed_name=exposed_name),)),)
            ),
            gateway=SimpleNamespace(registry=RemoteRegistry()),
        )

    registry = build_runtime_tool_registry(runtime("mcp_lookup"))
    assert registry.resolve("mcp_lookup", "mon03") is remote_spec
    assert registry.resolve("okf_search", "mon03") is not None

    with pytest.raises(RuntimeError, match="collide"):
        build_runtime_tool_registry(runtime("okf_search"))


def test_prod_okf_adapter_requires_reader_dsn(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("KP_DATABASE_URL", "postgresql://writer/db")
    monkeypatch.delenv("KP_APP_DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="KP_APP_DATABASE_URL"):
        build_okf_adapter(embedder=lambda _text: [0.0] * 1536)


def test_runtime_okf_adapter_never_falls_back_to_writer_dsn(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("KP_DATABASE_URL", "postgresql://writer/db")
    monkeypatch.delenv("KP_APP_DATABASE_URL", raising=False)

    assert build_okf_adapter(embedder=lambda _text: [0.0] * 1536) is None


def test_okf_read_and_ingest_adapters_have_separate_write_authority(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("APP_ENV", "dev")

    def factory():
        return None

    reader = build_okf_adapter(conn_factory=factory, embedder=lambda _text: [0.0] * 1536)
    writer = build_okf_ingest_adapter(
        conn_factory=factory,
        embedder=lambda _text: [0.0] * 1536,
    )

    assert reader is not None and writer is not None
    with pytest.raises(RuntimeError, match="read-only"):
        reader.ensure_schema()
    assert writer._connect_writer is factory


def test_okf_default_embedder_requires_run_context_and_state_ledger(
    monkeypatch: pytest.MonkeyPatch,
):
    import src.infrastructure.composition as composition

    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    def forbidden_gateway(_conn_factory=None):
        raise AssertionError("gateway must not be built without durable run context")

    monkeypatch.setattr(composition.runtime, "build_model_gateway", forbidden_gateway)

    assert build_okf_adapter(conn_factory=lambda: None) is None


def test_okf_default_embedder_uses_exact_run_context_and_state_factory(
    monkeypatch: pytest.MonkeyPatch,
):
    import src.infrastructure.composition as composition
    from src.domain.interfaces.ports import EmbeddingResult, ModelDecision

    from test.builders import make_model_usage, make_run_context

    model = "text-embedding-3-small"
    context = make_run_context(
        model_name="deepseek-chat",
        lease_owner="worker-1",
        run_version=0,
        model_call_id="graph:decide:1",
    )
    context = replace(
        context,
        policy=replace(
            context.policy,
            allowed_models=("deepseek-chat",),
            provider_allowlist=("deepseek", "openai"),
            embedding_provider="openai",
            embedding_model=model,
        ),
    )
    seen = []

    class Gateway:
        def embed(self, request, policy, budget):
            seen.append((request, policy, budget))
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.EXECUTE,
                vector=(0.25,),
                usage=make_model_usage(model_name=model, output_tokens=0),
            )

    def state_conn_factory():
        return None

    built_with = []
    ledgers = []
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("KP_EMBEDDING_MODEL", model)

    # ⚠️ 2026-08-18: `budget_ledger` 주입구가 생기면서 이 대역이 깨졌다(결정 ⓑ). 좁은 실행
    #    에서는 안 보이고 전체 스위트에서만 드러난 자리다 — 대역은 실물 시그니처를 따라와야
    #    한다. 받은 값을 버리지 않고 함께 단언해, 다음에 이 인자의 의미가 바뀌면 여기가 본다.
    def _gateway(conn_factory=None, *, budget_ledger=None, **_kw):
        built_with.append(conn_factory)
        ledgers.append(budget_ledger)
        return Gateway()

    monkeypatch.setattr(composition.runtime, "build_model_gateway", _gateway)

    adapter = build_okf_adapter(
        conn_factory=lambda: None,
        run_context=context,
        state_conn_factory=state_conn_factory,
    )

    assert adapter is not None
    assert adapter._embed_vec("query", tenant=context.identity.tenant_id) == "[0.25]"
    assert built_with == [state_conn_factory]
    # 🔒 호출자가 run context 를 **직접 주면** 그것은 인입 배치가 아니라 run 위의 호출이다 —
    #    플랫폼 탈출구가 아니라 durable 원장(기본값)이 쓰여야 한다.
    assert ledgers == [None], f"이 경로에 원장이 주입됐다: {ledgers}"
    assert seen[0][0].identity is context.identity
    assert seen[0][1] is context.policy
    assert seen[0][2] is context.control.token_budget


def test_knowledge_retrieval_forwards_run_context_and_state_factory(
    monkeypatch: pytest.MonkeyPatch,
):
    import src.infrastructure.composition as composition

    from test.builders import make_run_context

    context = make_run_context(model_name="text-embedding-3-small")

    def state_factory():
        return None

    def kp_factory():
        return None

    seen = []
    adapter = object()
    monkeypatch.setattr(
        composition.runtime,
        "build_okf_adapter",
        lambda **kwargs: seen.append(kwargs) or adapter,
    )

    use_case = build_knowledge_retrieval(
        conn_factory=kp_factory,
        run_context=context,
        state_conn_factory=state_factory,
    )

    assert use_case is not None
    assert seen == [
        {
            "conn_factory": kp_factory,
            "run_context": context,
            "state_conn_factory": state_factory,
        }
    ]


def test_prod_okf_adapter_rejects_injected_embedder(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "prod")

    with pytest.raises(RuntimeError, match="injected embedder"):
        build_okf_adapter(conn_factory=lambda: None, embedder=lambda _text: [0.0] * 1536)


def test_okf_default_embedder_rejects_model_with_incompatible_dimension(
    monkeypatch: pytest.MonkeyPatch,
):
    from test.builders import make_run_context

    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("KP_EMBEDDING_MODEL", "text-embedding-3-large")

    with pytest.raises(RuntimeError, match="1536-dimensional"):
        build_okf_adapter(
            conn_factory=lambda: None,
            run_context=make_run_context(model_name="text-embedding-3-large"),
            state_conn_factory=lambda: None,
        )
