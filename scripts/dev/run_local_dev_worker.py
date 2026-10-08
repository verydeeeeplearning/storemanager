"""로컬 개발 전용 worker 진입점 - 라이브 e2e 가 `/tick` 을 HTTP 로 부르기 위한 것.

## 왜 별도 진입점인가

`/tick` 은 worker 앱(`src.infrastructure.api.worker_main:app`)이 소유하고 api 앱에는 없다
(PLAN_62 D62-04). 그런데 로컬에서 앱을 띄우는 `run_local_dev_api.py` 는 api 앱만 띄운다. 그래서
Playwright 가 같은 프로세스에서 tick 을 부를 수 없는 라이브 e2e 는 api 포트의 `/tick` 을 쏘고
404 를 받았다(PLAN_70 D-56). 시연 시드는 프로세스 안에서 `build_tick_runtime()` 을 부르면 되지만
(D-25), 브라우저 시험은 HTTP 가 필요하다.

이 파일은 **배포와 같은 앱 객체** `worker_main.app` 을 로컬 포트에 띄운다. 로컬용으로 따로
조립하지 않는다. 따로 조립하면 라이브 e2e 가 검증하는 것이 배포 표면이 아니라 사본이 된다.
바뀌는 것은 환경 변수 넷(아래)뿐이다.

## 이 파일이 `/tick` 인증을 고정한다 - 그래서 5겹으로 막는다

1. **배포 이미지에 실리지 않는다.** `deploy/api/Dockerfile` 은 `scripts/` 를 파일 단위
   허용목록으로만 복사한다. 이 파일은 그 목록에 없다.
2. **`APP_ENV=prod` 면 환경을 바꾸기 전에 거부한다.**
3. **상태 DB 이름이 `LOCAL_DEV_DATABASES` 에 없으면 거부한다.** worker 의 tick 은 api 와 달리
   **모든 테넌트** 의 실행 대기 run 을 claim 한다. 운영 DB 를 가리킨 로컬 프로세스가 운영 run
   을 집행하는 사고를 이름 집합으로 막는다.
4. **`/tick` 토큰은 상수 하나만 통과한다.** `TICK_AUTH_MODE` 와 `TICK_SHARED_SECRET` 을 덮어쓴다.
   셸에 남은 값이 이기면 라이브 하네스(`e2e/live/harness.ts` 의 `LIVE_TICK_TOKEN`)가 아는 값과
   어긋나 `/tick` 이 401 이 된다.
5. **바인딩 주소는 `127.0.0.1` 로 코드에 고정한다.** 인자나 환경 변수로 바꿀 수 없다.

`test/unit/test_local_dev_worker_guard.py` 가 다섯을 코드로 고정하고,
`test/unit/test_live_e2e_harness_contract.py` 가 토큰·포트 배선을 고정한다.

## 사용

    DATABASE_URL=postgresql://app:app@127.0.0.1:5433/storeos_dev \\
        uv run python scripts/dev/run_local_dev_worker.py

포트는 `LOCAL_DEV_WORKER_PORT` (기본 8081)로 정한다. api 의 `LOCAL_DEV_API_PORT` 는 읽지 않는다.
호출은 다음과 같다.

    curl -X POST http://127.0.0.1:8081/tick -H "Authorization: Bearer e2e-mock-tick-token"

모델 키는 api 와 같이 `uv run --env-file .env` 로 받는다. 키가 없으면 tick 은 돌지만 모델이 필요한
run 은 오류로 끝난다.
"""

from __future__ import annotations

import os
import sys
from collections.abc import MutableMapping
from pathlib import Path
from urllib.parse import urlsplit

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# E402: 위 `sys.path` 삽입 뒤에 와야 한다 - 이 스크립트는 레포 루트 밖에서도 실행된다.
from scripts.dev import run_local_dev_api  # noqa: E402
from src.infrastructure.app_env import is_prod  # noqa: E402

LOCAL_DEV_TICK_TOKEN = "e2e-mock-tick-token"
"""라이브 하네스(`e2e/live/harness.ts` 의 `LIVE_TICK_TOKEN`)가 보내는 값과 같아야 한다.

비밀이 아니라 로컬 재현용 공개 상수다(`DEV_BEARER_TOKEN` 과 같은 성격). 운영에서 쓰이지 않게
막는 것은 값이 아니라 위 5겹이다.
"""

LOCAL_DEV_WORKER_PORT_DEFAULT = 8081
"""api 기본 포트(8080)와 겹치지 않는다."""

LOCAL_DEV_WORKER_HOST = "127.0.0.1"
"""🔒 상수다. 인자나 환경 변수로 열지 않는다."""


class LocalDevWorkerRefused(RuntimeError):
    """로컬 전용 조건을 만족하지 않아 worker 를 조립하지 않았다."""


class LocalDevWorkerInProduction(LocalDevWorkerRefused):
    """prod 에서 로컬 개발용 worker 를 조립하려 했다."""


class LocalDevWorkerForeignDatabase(LocalDevWorkerRefused):
    """상태 DB 가 이름이 정해진 로컬 개발 DB 가 아니다."""


def prepare_local_dev_worker_env(
    env: dict[str, str] | None = None,
) -> MutableMapping[str, str]:
    """worker 가 로컬에서 서려면 필요한 환경 변수를 채운다. 거부는 **채우기 전에** 한다.

    - `TICK_AUTH_MODE`, `TICK_SHARED_SECRET`: 항상 덮어쓴다(상수 토큰 하나).
    - `RUNTIME_ARTIFACT_MANIFEST_JSON`, `SERVICE_VERSION`, `RUNTIME_CANARY_SALT_VERSION`:
      api 와 같은 `enable_local_run_producer` 가 정한다. 설정된 값은 유지한다.
    """
    target: MutableMapping[str, str] = os.environ if env is None else env
    if is_prod(target):
        raise LocalDevWorkerInProduction(
            "run_local_dev_worker is a development-only entrypoint and must never assemble in prod"
        )
    # `config.state_db_dsn()` 과 같은 우선순위다. 다른 변수를 보면 검사한 DB 와 tick 이 여는
    # DB 가 달라진다.
    state_dsn = (target.get("DATABASE_URL") or target.get("STOREOS_APP_DSN") or "").strip()
    database = urlsplit(state_dsn).path.lstrip("/")
    if database not in run_local_dev_api.LOCAL_DEV_DATABASES:
        allowed = sorted(run_local_dev_api.LOCAL_DEV_DATABASES)
        raise LocalDevWorkerForeignDatabase(
            f"상태 DB {database!r} 는 로컬 개발 DB 가 아니다(허용: {allowed}). "
            "worker 의 tick 은 모든 테넌트의 실행 대기 run 을 처리한다."
        )
    target["TICK_AUTH_MODE"] = "shared_secret"
    target["TICK_SHARED_SECRET"] = LOCAL_DEV_TICK_TOKEN
    run_local_dev_api.enable_local_run_producer(env)
    return target


def build_local_dev_worker_app():
    """배포 진입점(`worker_main:app`)과 같은 앱 객체를 돌려준다.

    🔒 `worker_main` 은 import 시점에 환경 변수로 모듈 수준 `app` 을 조립한다. 그래서 환경을
    **먼저** 채운 뒤에 import 한다. 순서가 바뀌면 manifest 와 tick 시크릿이 빠진 앱이 서고,
    그 증상은 `/tick` 의 401 과 503 으로 나타나 원인(import 순서)과 닮지 않는다.
    """
    prepare_local_dev_worker_env()
    from src.infrastructure.api import worker_main

    return worker_main.app


def main() -> int:
    import uvicorn

    # Windows 콘솔 기본 코덱은 cp949 라 한글이 `UnicodeEncodeError` 로 죽는다.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    try:
        app = build_local_dev_worker_app()
    except LocalDevWorkerRefused as exc:
        print(f"거부: {exc}", file=sys.stderr)
        return 2

    port = int(os.environ.get("LOCAL_DEV_WORKER_PORT", str(LOCAL_DEV_WORKER_PORT_DEFAULT)))
    print(
        f"로컬 개발 worker - http://{LOCAL_DEV_WORKER_HOST}:{port}/tick "
        "(고정 토큰 1개만 통과, prod 조립 불가, 로컬 개발 DB만 허용)"
    )
    uvicorn.run(app, host=LOCAL_DEV_WORKER_HOST, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
