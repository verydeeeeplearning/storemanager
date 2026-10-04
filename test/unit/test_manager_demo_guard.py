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
