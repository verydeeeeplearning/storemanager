"""PLAN68 M1 로컬 시연 도구의 안전장치 (`scripts/dev/manager_demo_gateway.py` 외 2개).

시연 도구는 고정 응답 Gateway, 공개된 합성 서명 키, 개발 한정 실행 허가를 함께 쓴다.
따라서 '운영에서는 쓰지 않는다'가 아니라 '운영에서는 조립할 수 없다'가 코드로 성립해야 한다.

여기서 고정하는 것은 다음과 같다.

1. 시연 파일 3개가 배포 이미지 COPY 목록에 없다.
2. Gateway, 환경 변수 설정, tick 조립이 `APP_ENV=prod`에서 생성 시점에 거부된다.
3. 환경 변수 설정만으로 대화 접수 준비 probe가 참이 된다(시연이 503으로 막히지 않는다).
4. Gateway는 서버가 요청에 넣은 선택지만 고르고, 화면 문장에 '고정 모델'을 표시한다.
5. 시드는 로컬 dev DB 이름이 아니면 연결하기 전에 거부한다.
6. 합성 서명 키 값이 `src/`에 들어가지 않는다.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _REPO_ROOT / "scripts" / "dev" / "manager_demo_gateway.py"
_RUNNER = _REPO_ROOT / "scripts" / "dev" / "run_manager_demo.py"
_SEED = _REPO_ROOT / "scripts" / "seed" / "seed_manager_demo.py"
_E2E_API = _REPO_ROOT / "e2e" / "manager" / "fixtures" / "start_api.py"
_WORK_FIXTURE = _REPO_ROOT / "e2e" / "manager" / "fixtures" / "work_controls.py"
_MARGIN_FIXTURE = _REPO_ROOT / "e2e" / "manager" / "fixtures" / "margin_reobserve.py"
_PROD_ENVS = ({"APP_ENV": "prod"}, {"APP_ENV": "production"})


def _load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[path.stem] = module
    spec.loader.exec_module(module)
    return module


def test_demo_files_are_not_shipped_in_the_api_image() -> None:
    dockerfile = (_REPO_ROOT / "deploy" / "api" / "Dockerfile").read_text(encoding="utf-8")
    copied = [
        line.split()[1]
        for line in dockerfile.splitlines()
        if line.startswith("COPY ") and "scripts" in line and len(line.split()) > 1
    ]
    assert copied, "Dockerfile 에서 scripts COPY 를 찾지 못했다. 검사가 공허해졌다."
    assert "scripts" not in copied
    for path in (_GATEWAY, _RUNNER, _SEED):
        relative = path.relative_to(_REPO_ROOT).as_posix()
        assert relative not in copied, f"{relative} 가 배포 이미지에 실린다"
        assert path.parent.relative_to(_REPO_ROOT).as_posix() not in copied


def test_e2e_api_discards_inherited_libpq_and_maintenance_profiles() -> None:
    module = _load(_E2E_API)
    app = "postgresql://app:app@127.0.0.1:55468/storeos_dev_plan68_e2e"
    admin = app.replace("app:app", "postgres:postgres")
    target = {
        "APP_ENV": "dev",
        "DATABASE_URL": app,
        "STOREOS_SERVICE_DSN": admin,
        "MANAGER_MESSAGE_MAINTENANCE_DSN": "postgresql://example.invalid/other_db",
        "PGSERVICE": "different_project",
        "PGSERVICEFILE": "/different-project/service.conf",
        "PGSYSCONFDIR": "/different-project",
        "PGOPTIONS": "-c search_path=other",
        "PGHOSTADDR": "192.0.2.1",
    }
    module.configure_environment(target)
    assert target["MANAGER_MESSAGE_MAINTENANCE_DSN"] == admin
    assert target["STOREOS_APP_DSN"] == app
    assert target["PGHOSTADDR"] == "127.0.0.1"
    assert all(
        name not in target for name in ("PGSERVICE", "PGSERVICEFILE", "PGSYSCONFDIR", "PGOPTIONS")
    )


@pytest.mark.parametrize("path", [_E2E_API, _MARGIN_FIXTURE, _WORK_FIXTURE])
def test_manager_fixtures_load_when_pytest_owns_the_e2e_package(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in tuple(sys.modules):
        if name == "e2e" or name.startswith("e2e."):
            monkeypatch.delitem(sys.modules, name)
    package = ModuleType("e2e")
    package.__path__ = [str(_REPO_ROOT / "test" / "e2e")]
    monkeypatch.setitem(sys.modules, "e2e", package)
    _load(path)


@pytest.mark.parametrize("key", ["DATABASE_URL", "STOREOS_SERVICE_DSN"])
def test_e2e_api_rejects_another_database_before_changing_child_environment(key: str) -> None:
    module = _load(_E2E_API)
    target = {
        "APP_ENV": "dev",
        "DATABASE_URL": "postgresql://app:app@127.0.0.1:55468/storeos_dev_plan68_e2e",
        "STOREOS_SERVICE_DSN": "postgresql://postgres:postgres@127.0.0.1:55468/storeos_dev_plan68_e2e",
        "PGSERVICE": "different_project",
    }
    target[key] = "postgresql://example.invalid/other_database"
    before = dict(target)
    with pytest.raises(SystemExit, match="named loopback E2E database"):
        module.configure_environment(target)
    assert target == before


@pytest.mark.parametrize("env", _PROD_ENVS)
def test_e2e_api_refuses_production_before_changing_child_environment(env: dict[str, str]) -> None:
    module = _load(_E2E_API)
    target = dict(env)
    with pytest.raises(RuntimeError):
        module.configure_environment(target)
    assert target == env


@pytest.mark.parametrize("env", _PROD_ENVS)
def test_the_fixed_gateway_refuses_to_assemble_in_production(env: dict[str, str]) -> None:
    module = _load(_GATEWAY)
    with pytest.raises(module.ManagerDemoInProduction):
        module.ManagerDemoGateway(env)


@pytest.mark.parametrize("env", _PROD_ENVS)
def test_the_demo_environment_refuses_production(env: dict[str, str]) -> None:
    module = _load(_RUNNER)
    target = dict(env)
    with pytest.raises(module.ManagerDemoInProduction):
        module.enable_manager_demo(target)
    assert "MANAGER_RUN_ADMISSION" not in target, "거부 전에 환경 변수를 바꿨다"


@pytest.mark.parametrize("env", _PROD_ENVS)
def test_the_demo_tick_refuses_production_before_connecting(env: dict[str, str]) -> None:
    module = _load(_RUNNER)
    with pytest.raises(module.ManagerDemoInProduction):
        module.build_manager_demo_tick(env)


def test_the_demo_environment_opens_message_intake(monkeypatch: pytest.MonkeyPatch) -> None:
    """대화 접수는 tick 이 처리할 수 있을 때만 열린다. 시연 설정이 그 조건을 모두 채워야 한다."""
    from src.infrastructure.composition import parts

    module = _load(_RUNNER)
    target = {
        "APP_ENV": "dev",
        "DATABASE_URL": "postgresql://app:app@127.0.0.1:5433/storeos_dev",
        # `.env` 의 `KEY=` 처럼 빈 값은 미설정으로 본다.
        "MANAGER_RUN_ADMISSION": "",
    }
    module.enable_manager_demo(target)

    for name, value in target.items():
        monkeypatch.setenv(name, value)
    assert parts.manager_message_worker_configured() is True
    assert target["MANAGER_RUN_ADMISSION"] == "dev"
    assert target["MANAGER_CONVERSATIONS_ENABLED"] == "1"
    assert (
        target["MANAGER_MESSAGE_MAINTENANCE_DSN"]
        == "postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev"
    ), "유지보수 DSN 은 같은 DB 의 관리자 계정이어야 한다"
    keys = json.loads(target["MANAGER_DECISION_VALIDATION_KEYS_JSON"])
    assert keys == {module.DEV_TENANT_ID: module.SYNTHETIC_DECISION_KEY.hex()}
    manifest = json.loads(target["RUNTIME_ARTIFACT_MANIFEST_JSON"])
    assert "mgr01" in {item["capability"] for item in manifest["artifacts"]}


def test_explicit_settings_are_kept() -> None:
    module = _load(_RUNNER)
    target = {
        "APP_ENV": "dev",
        "DATABASE_URL": "postgresql://app:app@127.0.0.1:5433/storeos_qa",
        "MANAGER_SOURCE_FRESHNESS_SECONDS": "60",
    }
    module.enable_manager_demo(target)
    assert target["MANAGER_SOURCE_FRESHNESS_SECONDS"] == "60"
    assert target["MANAGER_MESSAGE_MAINTENANCE_DSN"].endswith("@127.0.0.1:5433/storeos_qa")


def _request(schema: str, payload: dict[str, Any]) -> Any:
    return SimpleNamespace(
        request_id="request-1",
        tool_schemas=({"function": {"name": schema}},),
        raw_payload={"messages": [{"role": "user", "content": json.dumps(payload)}]},
    )


def test_the_gateway_interprets_with_server_options_and_marks_the_fixed_model() -> None:
    module = _load(_GATEWAY)
    gateway = module.ManagerDemoGateway({"APP_ENV": "dev"})
    result = gateway.complete(
        _request(
            "ManagerInterpretationOutput",
            {"target_options": [{"option_ref": "target:7"}, {"option_ref": "target:8"}]},
        ),
        None,
        None,
    )
    [call] = result.tool_calls
    assert call.name == "ManagerInterpretationOutput"
    [item] = call.arguments["items"]
    assert item["target_tokens"] == ["target:7"]
    assert item["business_date"] == module.DEMO_BUSINESS_DATE
    assert item["work_summary"].startswith("고정 모델 시연:")
    assert gateway.stages == ["interpret"]


def test_the_gateway_plans_only_from_supplied_facts() -> None:
    module = _load(_GATEWAY)
    gateway = module.ManagerDemoGateway({"APP_ENV": "dev"})
    result = gateway.complete(
        _request(
            "ManagerNextActionOutput",
            {"facts": [{"ref": "fact:a"}, {"ref": "fact:b"}], "expected_results": ["result:1"]},
        ),
        None,
        None,
    )
    [call] = result.tool_calls
    assert call.arguments["action_kind"] == "propose_action"
    assert call.arguments["basis_refs"] == ["fact:b"]
    assert call.arguments["expected_result_ref"] == "result:1"
    with pytest.raises(module.UnsupportedDemoRequest):
        gateway.complete(_request("SomethingElse", {}), None, None)


def test_the_gateway_accepts_an_explicit_canonical_demo_day() -> None:
    module = _load(_GATEWAY)
    gateway = module.ManagerDemoGateway(
        {"APP_ENV": "dev", "STOREOS_MANAGER_DEMO_BUSINESS_DATE": "2026-10-05"}
    )
    [call] = gateway.complete(
        _request("ManagerInterpretationOutput", {"target_options": [{"option_ref": "target:7"}]}),
        None,
        None,
    ).tool_calls
    assert call.arguments["items"][0]["business_date"] == "2026-10-05"


@pytest.mark.parametrize("coverage", ["partial", "complete", "unknown"])
def test_demo_reassessment_uses_the_real_tool_result(coverage: str) -> None:
    module = _load(_GATEWAY)
    gateway = module.ManagerDemoGateway({"APP_ENV": "dev"})
    request = _request("ManagerNextActionOutput", {"facts": [{"ref": "case:accepted"}]})
    request.tool_schemas = (
        {"function": {"name": "manager_margin_evidence"}},
        *request.tool_schemas,
    )
    [read] = gateway.complete(request, None, None).tool_calls
    assert read.name == "manager_margin_evidence" and read.arguments == {}
    request.raw_payload["messages"].append(
        {"role": "tool", "content": json.dumps({"projection": {"signals": {"coverage": coverage}}})}
    )
    [decision] = gateway.complete(request, None, None).tool_calls
    assert decision.name == "ManagerNextActionOutput"
    assert decision.arguments["basis_refs"] == ["case:accepted"]
    assert decision.arguments["action_kind"] == (
        "compute" if coverage == "complete" else "request_missing_input"
    )
    assert decision.arguments["tool_name"] == (
        "manager_margin_compute" if coverage == "complete" else None
    )
    assert gateway.stages == ["reassess-tool", "reassess"]


@pytest.mark.parametrize("day", ["today", "2026-1-5", "2026-02-30"])
def test_the_gateway_refuses_an_invalid_demo_day(day: str) -> None:
    module = _load(_GATEWAY)
    with pytest.raises(ValueError):
        module.ManagerDemoGateway({"APP_ENV": "dev", "STOREOS_MANAGER_DEMO_BUSINESS_DATE": day})


def test_demo_tick_passes_existing_recheck_and_reassessment_consumers(monkeypatch) -> None:
    from src.infrastructure.composition import config, parts, runtime

    module = _load(_RUNNER)
    manager = SimpleNamespace(
        staged_admission=lambda *a: None,
        intake_for=object(),
        plan_for=object(),
        recheck_for=object(),
        reassess_for=object(),
        agent_for=None,
    )
    driver_args = {}
    manager_args = {}
    tick_args = {}
    monkeypatch.setattr(config, "state_db_dsn", lambda: "synthetic-app")
    monkeypatch.setenv("MANAGER_MESSAGE_MAINTENANCE_DSN", "synthetic-maintenance")
    monkeypatch.setattr(config, "_conn_factory", lambda dsn: lambda: None)
    monkeypatch.setattr(parts, "build_runtime_artifact_resolver", lambda: object())
    monkeypatch.setattr(
        runtime,
        "build_manager_message_runtime",
        lambda *a, **kw: manager_args.update(kw) or manager,
    )
    monkeypatch.setattr(runtime, "build_agent_tick_driver", lambda **kw: driver_args.update(kw))
    monkeypatch.setattr(
        runtime, "build_tick_runtime", lambda **kw: tick_args.update(kw) or (lambda: {})
    )
    module.build_manager_demo_tick({"APP_ENV": "dev"})
    assert driver_args.get("manager_recheck_for") is manager.recheck_for
    assert driver_args.get("manager_reassess_for") is manager.reassess_for
    from src.infrastructure.observability.runtime_trace import (
        ActiveRuntimeTracer,
        PostgresTrajectoryStore,
    )

    tracer = manager_args["tracer"]
    assert isinstance(tracer, ActiveRuntimeTracer)
    assert isinstance(tracer._trajectory, PostgresTrajectoryStore)
    assert tracer is driver_args["tracer"] is tick_args["runtime_tracer"]
    assert tick_args["trace_exporter"]._tracer is None


@pytest.mark.parametrize("env", _PROD_ENVS)
def test_the_seed_refuses_production_before_connecting(
    env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _load(_SEED)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(Exception) as refused:
        module.main(["postgresql://postgres:postgres@127.0.0.1:1/storeos_dev"])
    assert type(refused.value).__name__ == "ManagerDemoInProduction"


def test_the_seed_refuses_a_non_dev_database_before_connecting() -> None:
    module = _load(_SEED)
    with pytest.raises(SystemExit, match="로컬 dev DB"):
        module.main(["postgresql://postgres:postgres@127.0.0.1:5433/storeos"])


def test_the_runner_allows_only_the_named_plan68_e2e_database() -> None:
    module = _load(_RUNNER)
    module._require_local_dev_database(
        "postgresql://app:app@127.0.0.1:55468/storeos_dev_plan68_e2e"
    )
    for name in ("storeos_k05", "storeos_dev_backup", "storeos_dev_plan68_e2e_backup"):
        with pytest.raises(SystemExit, match="로컬 dev DB"):
            module._require_local_dev_database(f"postgresql://app:app@127.0.0.1:55468/{name}")


@pytest.mark.parametrize("suffix", ["?hostaddr=192.0.2.1", "?dbname=storeos_k05", "#elsewhere"])
def test_e2e_fixture_refuses_connection_overrides(suffix: str) -> None:
    module = _load(_WORK_FIXTURE)
    with pytest.raises(SystemExit, match="named loopback"):
        module.guard(
            f"postgresql://postgres:postgres@127.0.0.1:55468/storeos_dev_plan68_e2e{suffix}"
        )


def test_e2e_fixture_pins_effective_host_and_database(monkeypatch) -> None:
    from scripts.e2e import manager_test_profile

    module = _load(_WORK_FIXTURE)
    seen = {}
    monkeypatch.setenv("PGHOSTADDR", "192.0.2.1")
    monkeypatch.setattr(
        manager_test_profile.psycopg, "connect", lambda dsn, **kw: seen.update(dsn=dsn, **kw)
    )
    module.connect("postgresql://postgres:postgres@127.0.0.1:55468/storeos_dev_plan68_e2e")
    assert seen["hostaddr"] == "127.0.0.1"
    assert seen["dbname"] == "storeos_dev_plan68_e2e"
    assert seen["options"] == "" and seen["connect_timeout"] == 5


def test_demo_day_seeding_preserves_prior_rows_and_replays_one_day(monkeypatch) -> None:
    monkeypatch.delenv("STOREOS_MANAGER_DEMO_BUSINESS_DATE", raising=False)
    baseline = _load(_SEED)
    baseline_ids = baseline.MENU_COST_ID, baseline.SALE_ID
    monkeypatch.setenv("STOREOS_MANAGER_DEMO_BUSINESS_DATE", "2026-10-05")
    dated = _load(_SEED)
    dated_ids = dated.MENU_COST_ID, dated.SALE_ID
    assert all(new != old for new, old in zip(dated_ids, baseline_ids, strict=True))
    replay = _load(_SEED)
    assert (replay.MENU_COST_ID, replay.SALE_ID) == dated_ids
    writes = []
    dated._seed_margin_source(SimpleNamespace(execute=lambda sql, params: writes.append(params)))
    assert len(writes) == 2
    assert all(params[-1] == "2026-10-05" for params in writes)
    assert writes[1][3] == "2026-10-05T09:00:00Z"
    monkeypatch.delenv("STOREOS_MANAGER_DEMO_BUSINESS_DATE")
    restored = _load(_SEED)
    assert (restored.MENU_COST_ID, restored.SALE_ID) == baseline_ids


def test_the_synthetic_key_never_enters_src() -> None:
    module = _load(_RUNNER)
    marker = module.SYNTHETIC_DECISION_KEY.decode()
    assert len(module.SYNTHETIC_DECISION_KEY) >= 32, "DB 제약은 32바이트 이상이다"
    offenders = [
        path.relative_to(_REPO_ROOT).as_posix()
        for path in (_REPO_ROOT / "src").rglob("*.py")
        if marker in path.read_text(encoding="utf-8", errors="ignore")
    ]
    assert offenders == []


def test_other_due_runs_counts_only_non_manager_claimable_runs() -> None:
    """시연 tick 은 mgr01 이 아닌 run 이 있으면 멈춘다. 그 판정이 claim 조건과 같은 상태를 본다."""
    from src.infrastructure.kernel.run_queue import CLAIMABLE_STATES

    module = _load(_RUNNER)
    seen: list[tuple[str, tuple[Any, ...]]] = []

    class _Cursor:
        def __enter__(self) -> _Cursor:
            return self

        def __exit__(self, *_exc: object) -> None:
            return None

        def execute(self, sql: str, params: tuple[Any, ...]) -> None:
            seen.append((sql, params))

        def fetchone(self) -> tuple[int]:
            return (3,)

    class _Conn(_Cursor):
        def cursor(self) -> _Cursor:
            return _Cursor()

    assert module.other_due_runs(lambda: _Conn()) == 3
    [(sql, params)] = seen
    assert "capability <> 'mgr01'" in sql and "execution_mode = 'live'" in sql
    assert params == (list(CLAIMABLE_STATES),)
