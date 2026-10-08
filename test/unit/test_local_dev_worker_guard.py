"""로컬 개발 전용 worker 진입점의 안전장치 (`scripts/dev/run_local_dev_worker.py`).

이 진입점은 worker 앱(`worker_main.app`)을 로컬에서 띄워 라이브 e2e 가 `/tick` 을 HTTP 로
부르게 한다(PLAN_70 D-56). worker 의 `/tick` 은 **모든 테넌트의 실행 대기 run 을 claim** 하므로,
실수로 운영 DB 를 가리키면 로컬 프로세스가 운영 run 을 집행한다. 그래서 api 진입점의 3겹
가드(`test_local_dev_api_guard.py`)에 더해 다음을 코드로 고정한다.

1. 배포 이미지에 실리지 않는다 (Dockerfile 이 `scripts/` 를 파일 단위로만 복사한다)
2. `APP_ENV=prod` 면 **환경을 바꾸기 전에** 거부한다
3. 상태 DB 이름이 이름이 정해진 로컬 개발 DB 집합에 없으면 거부한다
4. `/tick` 인증은 상수 토큰 하나만 통과한다 (`TICK_AUTH_MODE` 와 `TICK_SHARED_SECRET` 을 덮어쓴다)
5. 바인딩 주소는 루프백뿐이다
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO_ROOT / "scripts" / "dev" / "run_local_dev_worker.py"
_LOCAL_DSN = "postgresql://app:app@127.0.0.1:5433/storeos_live"


def _load():
    spec = importlib.util.spec_from_file_location("run_local_dev_worker", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_local_dev_worker"] = module
    spec.loader.exec_module(module)
    return module


def test_the_dev_worker_entrypoint_is_not_shipped_in_the_api_image() -> None:
    """🔒 1겹 - 이미지에 없으면 운영에서 실행될 방법 자체가 없다."""
    dockerfile = (_REPO_ROOT / "deploy" / "api" / "Dockerfile").read_text(encoding="utf-8")
    copied = [
        line.split()[1]
        for line in dockerfile.splitlines()
        if line.startswith("COPY ") and "scripts" in line and len(line.split()) > 1
    ]

    assert copied, "Dockerfile 에서 scripts COPY 를 못 찾았다 - 검사가 공허해졌다"
    assert "scripts" not in copied, "scripts/ 를 통째로 복사하면 dev 진입점이 이미지에 실린다"
    assert "scripts/dev/run_local_dev_worker.py" not in copied


@pytest.mark.parametrize("app_env", ["prod", "production", "PROD", " Production "])
def test_it_refuses_production_before_it_changes_the_environment(app_env: str) -> None:
    """🔒 2겹 - 거부는 **환경을 바꾸기 전**이어야 한다.

    manifest 와 tick 시크릿을 먼저 채우고 나서 거부하면, 거부된 프로세스의 환경에 로컬용
    값이 남는다. 별칭(`production`)도 `app_env` 정본이 같은 판정으로 정규화한다.
    """
    module = _load()
    env = {"APP_ENV": app_env, "DATABASE_URL": _LOCAL_DSN}

    with pytest.raises(module.LocalDevWorkerInProduction):
        module.prepare_local_dev_worker_env(env)

    assert env == {"APP_ENV": app_env, "DATABASE_URL": _LOCAL_DSN}, (
        "거부했는데 환경이 바뀌었다 - 로컬용 시크릿이 남는다"
    )


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql://app:app@127.0.0.1:5433/storeos",  # pytest 공유 DB
        "postgresql://app:app@127.0.0.1:5433/storeos_dev_backup",  # 접두사 일치
        "postgresql://app:app@db.example.com:5432/postgres",  # 원격 DB
        "postgresql://app:app@127.0.0.1:5433/",  # 이름 없음
        "",  # 미설정
    ],
    ids=["공유DB", "접두사일치", "원격DB", "이름없음", "미설정"],
)
def test_it_refuses_a_state_database_outside_the_named_local_set(dsn: str) -> None:
    """🔒 3겹 - tick 은 **모든 테넌트** 의 run 을 claim 한다. DB 이름이 마지막 방어선이다.

    허용은 `LOCAL_DEV_DATABASES` 의 **정확한 이름 집합** 이다. 접두사 검사는
    `storeos_dev_backup` 같은 이름을 조용히 통과시킨다.
    """
    module = _load()
    env = {"DATABASE_URL": dsn}

    with pytest.raises(module.LocalDevWorkerForeignDatabase):
        module.prepare_local_dev_worker_env(env)

    assert "TICK_SHARED_SECRET" not in env, "거부했는데 tick 시크릿이 채워졌다"


def test_it_reads_the_state_database_in_the_same_priority_as_the_runtime() -> None:
    """`config.state_db_dsn()` 은 `DATABASE_URL` 을 먼저, 없으면 `STOREOS_APP_DSN` 을 읽는다.

    진입점이 다른 변수를 보면 **검사한 DB 와 tick 이 여는 DB 가 달라진다.**
    """
    module = _load()

    refused = {"DATABASE_URL": "postgresql://a@h/storeos", "STOREOS_APP_DSN": _LOCAL_DSN}
    with pytest.raises(module.LocalDevWorkerForeignDatabase):
        module.prepare_local_dev_worker_env(refused)

    accepted = {"STOREOS_APP_DSN": _LOCAL_DSN}
    module.prepare_local_dev_worker_env(accepted)


def test_it_accepts_every_named_local_database() -> None:
    """양성 대조. 위 거부 검사만 있으면 '전부 거부' 도 통과한다."""
    module = _load()
    dev_api = module.run_local_dev_api

    for name in sorted(dev_api.LOCAL_DEV_DATABASES):
        env = {"DATABASE_URL": f"postgresql://app:app@127.0.0.1:5433/{name}"}
        module.prepare_local_dev_worker_env(env)
        assert env["TICK_SHARED_SECRET"] == module.LOCAL_DEV_TICK_TOKEN, name


def test_it_arms_the_run_producer_like_the_dev_api_does() -> None:
    """worker 가 claim 한 run 을 구동하려면 api 와 같은 artifact manifest 가 필요하다.

    manifest 가 없으면 아티팩트 resolver 가 `None` 이 되어 tick 이 **오류 없이 큐를 비운다**
    (`enable_local_run_producer` docstring). 같은 함수를 불러 사본을 만들지 않는다.
    """
    module = _load()
    env = {"DATABASE_URL": _LOCAL_DSN}

    module.prepare_local_dev_worker_env(env)

    manifest = json.loads(env["RUNTIME_ARTIFACT_MANIFEST_JSON"])
    assert manifest["artifacts"], "manifest 에 아티팩트가 없다"
    assert env["SERVICE_VERSION"] == manifest["deployment_id"]


def test_tick_auth_is_one_fixed_token_even_if_the_shell_set_another(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔒 4겹 - 상수 하나만 통과한다. 셸에 남은 운영용 설정은 이긴다고 두지 않는다.

    `TICK_AUTH_MODE=google_oidc` 가 셸에 남아 있으면 worker 는 로컬에서 만들 수 없는 OIDC
    토큰을 요구한다. `TICK_SHARED_SECRET` 이 남아 있으면 라이브 하네스가 아는 상수와 어긋난다.
    둘 다 덮어쓴다.
    """
    from src.infrastructure.api.internal_surface import make_internal_authorizer
    from src.infrastructure.composition import parts
    from starlette.requests import Request

    module = _load()
    env = {
        "DATABASE_URL": _LOCAL_DSN,
        "TICK_AUTH_MODE": "google_oidc",
        "TICK_SHARED_SECRET": "a-secret-from-the-shell",
    }
    module.prepare_local_dev_worker_env(env)

    assert env["TICK_AUTH_MODE"] == "shared_secret"
    assert env["TICK_SHARED_SECRET"] == module.LOCAL_DEV_TICK_TOKEN

    # 값이 실제로 composition 의 정본 빌더를 통과해 같은 시크릿이 되는가.
    monkeypatch.setenv("TICK_AUTH_MODE", env["TICK_AUTH_MODE"])
    monkeypatch.setenv("TICK_SHARED_SECRET", env["TICK_SHARED_SECRET"])
    secret = parts.build_tick_auth_secret()
    verifier = parts.build_tick_token_verifier()
    assert secret == module.LOCAL_DEV_TICK_TOKEN
    assert verifier is None

    authorized = make_internal_authorizer(secret, verifier)

    def request(header: str | None) -> Request:
        headers = [] if header is None else [(b"authorization", header.encode())]
        return Request({"type": "http", "method": "POST", "path": "/tick", "headers": headers})

    assert authorized(request(f"Bearer {module.LOCAL_DEV_TICK_TOKEN}"))
    assert not authorized(request("Bearer something-else"))
    assert not authorized(request("Bearer a-secret-from-the-shell"))
    assert not authorized(request(None))


def test_it_binds_to_loopback_only_and_reads_its_port_from_its_own_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔒 5겹 - 바인딩 주소는 인자가 아니라 코드에 고정된 루프백이다.

    포트는 api 와 **다른 변수** 로 읽는다. 같은 변수를 읽으면 라이브 스위트가 두 서버를 같은
    포트에 띄우려다 한쪽이 죽는다.
    """
    import uvicorn

    module = _load()
    calls: list[tuple[object, dict[str, object]]] = []
    sentinel = object()
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: calls.append((app, kwargs)))
    monkeypatch.setattr(module, "build_local_dev_worker_app", lambda: sentinel)
    monkeypatch.setenv("DATABASE_URL", _LOCAL_DSN)
    monkeypatch.delenv("LOCAL_DEV_WORKER_PORT", raising=False)
    monkeypatch.setenv("LOCAL_DEV_API_PORT", "9999")  # api 변수는 읽지 않는다

    assert module.main() == 0
    monkeypatch.setenv("LOCAL_DEV_WORKER_PORT", "8199")
    assert module.main() == 0

    assert [(app, kw["host"], kw["port"]) for app, kw in calls] == [
        (sentinel, "127.0.0.1", module.LOCAL_DEV_WORKER_PORT_DEFAULT),
        (sentinel, "127.0.0.1", 8199),
    ]
    assert module.LOCAL_DEV_WORKER_PORT_DEFAULT != 8080, "api 기본 포트와 겹친다"


def test_main_does_not_start_a_server_when_the_guards_refuse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """거부는 서버가 뜨기 전이다. 뜬 뒤의 거부는 기동을 막은 것이 아니다."""
    import uvicorn

    module = _load()
    started: list[object] = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: started.append(args))

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STOREOS_APP_DSN", raising=False)
    assert module.main() == 2

    monkeypatch.setenv("DATABASE_URL", "postgresql://app:app@127.0.0.1:5433/storeos")
    assert module.main() == 2

    monkeypatch.setenv("DATABASE_URL", _LOCAL_DSN)
    monkeypatch.setenv("APP_ENV", "prod")
    assert module.main() == 2

    assert started == []


def test_the_app_it_serves_is_the_deploy_entrypoints_app_with_the_fixed_token() -> None:
    """🔴 관통 - 배포 진입점과 **같은 앱 객체** 가 고정 토큰으로만 `/tick` 을 연다.

    단위 검사는 환경 값이 맞다는 것까지만 말한다. 값이 실제 모듈 수준 조립
    (`worker_main.app`) 에 닿았는지는 프로세스를 새로 띄워야 확인된다 - 같은 프로세스에서는
    다른 시험이 이미 그 모듈을 import 해 두었을 수 있다.
    """
    probe = f"""
import json, sys
sys.path.insert(0, {str(_REPO_ROOT)!r})
from fastapi.testclient import TestClient
from scripts.dev.run_local_dev_worker import LOCAL_DEV_TICK_TOKEN, build_local_dev_worker_app

# 🔒 worker_main 을 먼저 import 하면 셸의 TICK_* 로 모듈 수준 앱이 조립된다(이 진입점이 막는 함정).
app = build_local_dev_worker_app()
from src.infrastructure.api import worker_main

# 드레인 중으로 만든다. 인증이 드레인보다 먼저라서(worker_main 의 순서 계약), 인증을 통과한 요청만
# 503 을 받고 tick 은 실행되지 않는다 - DB 에 연결하지 않고 인증 통과를 확인한다.
app.state.accepting_traffic = False
client = TestClient(app, raise_server_exceptions=False)
fixed = {{"Authorization": "Bearer " + LOCAL_DEV_TICK_TOKEN}}
report = {{
    "same_object": app is worker_main.app,
    "anonymous": client.post("/tick").status_code,
    "wrong": client.post("/tick", headers={{"Authorization": "Bearer nope"}}).status_code,
    "fixed": client.post("/tick", headers=fixed).status_code,
}}
# 조립이 연 연결 풀을 닫지 않으면 종료 때 풀 스레드마다 5초씩 기다린다(실측: 20초).
from src.infrastructure.composition import close_connection_pools
close_connection_pools()
print(json.dumps(report))
"""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("TICK_", "APP_ENV", "RUNTIME_", "STOREOS_", "DATABASE_URL"))
    }
    env.update(
        {
            # 연결하지 않는다 - 인증 판정은 tick 실행 전이다.
            "DATABASE_URL": "postgresql://app:app@127.0.0.1:1/storeos_dev",
            "TICK_AUTH_MODE": "google_oidc",
            "TICK_SHARED_SECRET": "a-secret-from-the-shell",
            "PYTHONUTF8": "1",
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        # 🔒 자식도 `PYTHONUTF8=1` 이라(위 env) 부모가 같은 인코딩으로 읽어야 한다.
        encoding="utf-8",
        timeout=180,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    report = json.loads(result.stdout.strip().splitlines()[-1])

    assert report["same_object"] is True
    assert report["anonymous"] == 401
    assert report["wrong"] == 401
    assert report["fixed"] == 503, f"고정 토큰이 인증을 통과하지 못했다: {report}"
