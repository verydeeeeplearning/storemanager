"""PLAN68 M1 로컬 텍스트 시연 실행기: 매니저 환경 변수, dev API, tick.

## 사용

먼저 `scripts/seed/seed_manager_demo.py`로 시연 행을 넣는다. 그다음 터미널 2개를 쓴다.

    uv run python scripts/dev/run_manager_demo.py api      # dev API (8080)
    uv run python scripts/dev/run_manager_demo.py tick     # 메시지 처리 1회
    uv run python scripts/dev/run_manager_demo.py tick --loop 5 --count 6

기본 DSN은 `127.0.0.1:5433/storeos_dev`이다. 다른 서버의 dev DB를 쓰면 DSN을 환경 변수로
지정한다. 시드는 관리자 DSN을 인자로 받는다. 예를 들어 55468 포트의 서버라면 다음과 같다.

    uv run python scripts/seed/seed_manager_demo.py
        postgresql://postgres:postgres@127.0.0.1:55468/storeos_dev
    DATABASE_URL=postgresql://app:app@127.0.0.1:55468/storeos_dev
        uv run python scripts/dev/run_manager_demo.py tick

(위 두 명령은 각각 한 줄로 실행한다.)

`MANAGER_MESSAGE_MAINTENANCE_DSN`을 지정하지 않으면 `DATABASE_URL`과 같은 서버·DB의
postgres 계정으로 정한다.

두 명령은 같은 `enable_manager_demo()`로 환경 변수를 정한다. API 프로세스는 이 설정이 있어야
대화 접수를 연다(`manager_message_worker_configured`). tick 프로세스는 같은 설정으로 매니저
메시지 runtime을 조립한다. 모델은 `ManagerDemoGateway`(고정 응답)이며 실 모델이 아니다.

## 환경 변수

빈 값은 미설정으로 보고 아래 기본값을 넣는다. 명시한 값은 바꾸지 않는다.
`DATABASE_URL`(기본 `storeos_dev` app 계정), `MANAGER_MESSAGE_MAINTENANCE_DSN`(같은 DB의
postgres 계정), `MANAGER_RUN_ADMISSION=dev`, 플래그 4개(`MANAGER_CONVERSATIONS_ENABLED`,
`MANAGER_MESSAGE_PROCESSING_ENABLED`, `MANAGER_INTENTS_ENABLED`, `MANAGER_DECISIONS_ENABLED`),
`MANAGER_CURSOR_SECRET`, `MANAGER_DECISION_VALIDATION_KEYS_JSON`,
`MANAGER_SOURCE_FRESHNESS_SECONDS`, `MANAGER_RETENTION_*`, `MANAGER_ACCEPTED_INTENT_RETENTION_*`,
그리고 `run_local_dev_api.enable_local_run_producer(include_manager=True)`가 정하는
`RUNTIME_ARTIFACT_MANIFEST_JSON`, `SERVICE_VERSION`, `RUNTIME_CANARY_SALT_VERSION`.

## 운영 차단과 합성 값

`SYNTHETIC_DECISION_KEY`와 `SYNTHETIC_CURSOR_SECRET`은 비밀이 아니라 로컬 재현용 공개
상수이다. 따라서 다음 3겹으로 운영에서 쓰이지 않게 한다.

1. 이 파일과 Gateway, 시드는 배포 이미지 COPY 목록에 없다.
2. `enable_manager_demo`, `ManagerDemoGateway`, `build_manager_demo_tick`은 `APP_ENV=prod`이면
   생성 시점에 거부한다. 또한 `manager_staged_admission()`은 운영에서 `MANAGER_RUN_ADMISSION=dev`를
   기동 실패로 처리한다.
3. CLI는 상태 DB 이름이 `LOCAL_DEV_DATABASES`에 없으면 실행하지 않는다.

`test/unit/test_manager_demo_guard.py`가 1, 2와 '합성 키 값이 `src/`에 없다'를 고정한다.

## tick이 다른 run을 건드리지 않게 하는 방법

tick은 capability를 구분하지 않고 실행 대상 run을 claim한다. 반면 시연 driver는 mgr01만
처리한다. 따라서 mgr01이 아닌 실행 대상 run이 하나라도 있으면 tick을 실행하지 않고
`OtherRunsPending`을 발생시킨다. 그 run은 `scripts/e2e/reset_demo_runs.py`로 정리하거나 일반 dev
API의 `/tick`으로 처리한 뒤 다시 실행한다.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from collections.abc import Callable, MutableMapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# E402: 위 `sys.path` 삽입 뒤에 와야 한다. 이 스크립트는 레포 루트 밖에서도 실행된다.
from scripts.dev.manager_demo_gateway import (  # noqa: E402
    FIXED_MODEL_NOTICE,
    ManagerDemoGateway,
    ManagerDemoInProduction,
    refuse_in_production,
)
from scripts.dev.run_local_dev_api import (  # noqa: E402
    DEV_TENANT_ID,
    LOCAL_DEV_DATABASES,
    enable_local_run_producer,
)

__all__ = [
    "DEV_TENANT_ID",
    "ManagerDemoInProduction",
    "OtherRunsPending",
    "SYNTHETIC_CURSOR_SECRET",
    "SYNTHETIC_DECISION_KEY",
    "build_manager_demo_tick",
    "enable_manager_demo",
]

SYNTHETIC_DECISION_KEY = b"local-dev-synthetic-manager-decision-key"
"""dev 전용 합성 결정 검증 키(40바이트).

시드가 `manager_decision_signing_keys`에 같은 값을 넣는다.
"""

SYNTHETIC_CURSOR_SECRET = "local-dev-synthetic-manager-cursor-secret"
"""dev 전용 합성 대화 커서 비밀. `_required_secret_bytes`의 32바이트 하한을 넘는다."""

DEFAULT_APP_DSN = "postgresql://app:app@127.0.0.1:5433/storeos_dev"


class OtherRunsPending(RuntimeError):
    """mgr01이 아닌 실행 대상 run이 있어 시연 tick이 그 run을 실패로 만들 수 있다."""


class NotManagerRun(RuntimeError):
    """시연 driver는 mgr01 run만 구동한다. 다른 run은 일반 `/tick`이 처리한다."""


def _blank(value: str | None) -> bool:
    return value is None or not value.strip()


def maintenance_dsn_for(app_dsn: str) -> str:
    """같은 DB의 postgres 계정 DSN. 처리 저장소가 `SET LOCAL ROLE`로 유지보수 역할을 쓴다."""
    parts = urlsplit(app_dsn)
    host = parts.hostname or "127.0.0.1"
    port = f":{parts.port}" if parts.port else ""
    netloc = f"postgres:postgres@{host}{port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def manager_demo_defaults(app_dsn: str) -> dict[str, str]:
    """`manager_message_worker_configured()`와 검토 API가 요구하는 값 전부."""
    week = str(7 * 24 * 3600)
    return {
        "MANAGER_RUN_ADMISSION": "dev",
        "MANAGER_CONVERSATIONS_ENABLED": "1",
        "MANAGER_MESSAGE_PROCESSING_ENABLED": "1",
        "MANAGER_INTENTS_ENABLED": "1",
        "MANAGER_DECISIONS_ENABLED": "1",
        "MANAGER_MESSAGE_MAINTENANCE_DSN": maintenance_dsn_for(app_dsn),
        "MANAGER_CURSOR_SECRET": SYNTHETIC_CURSOR_SECRET,
        "MANAGER_DECISION_VALIDATION_KEYS_JSON": json.dumps(
            {DEV_TENANT_ID: SYNTHETIC_DECISION_KEY.hex()}
        ),
        # 메시지 입력과 결정 근거의 유효 시간. 메시지 전송 뒤 하루 안에 tick과 확정을 하면 된다.
        "MANAGER_SOURCE_FRESHNESS_SECONDS": str(24 * 3600),
        "MANAGER_RETENTION_POLICY_REF": "retention:local-manager-demo",
        "MANAGER_RETENTION_SECONDS": week,
        "MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF": "retention:local-manager-demo-accepted",
        "MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS": week,
    }


def enable_manager_demo(env: dict[str, str] | None = None) -> MutableMapping[str, str]:
    """시연 환경 변수를 채운다. 빈 값은 미설정으로 보고, 명시한 값은 유지한다.

    🔒 운영이면 아무것도 바꾸기 전에 거부한다.
    """
    target: MutableMapping[str, str] = os.environ if env is None else env
    refuse_in_production(target)
    if _blank(target.get("DATABASE_URL")) and _blank(target.get("STOREOS_APP_DSN")):
        target["DATABASE_URL"] = DEFAULT_APP_DSN
    # `config.state_db_dsn()`과 같은 우선순위다.
    app_dsn = (target.get("DATABASE_URL") or target.get("STOREOS_APP_DSN") or "").strip()
    if urlsplit(app_dsn).path == "/storeos_dev_plan70_e2e":
        from scripts.dev.manager_plan70_demo import configure_plan70_demo

        configure_plan70_demo(target)
    for name, value in manager_demo_defaults(app_dsn).items():
        if urlsplit(app_dsn).path == "/storeos_dev_plan70_e2e" and name in {
            "MANAGER_DECISIONS_ENABLED",
            "MANAGER_DECISION_VALIDATION_KEYS_JSON",
        }:
            continue
        if _blank(target.get(name)):
            target[name] = value
    enable_local_run_producer(env, include_manager=True)
    manifest = json.loads(target["RUNTIME_ARTIFACT_MANIFEST_JSON"])
    if "mgr01" not in {item.get("capability") for item in manifest.get("artifacts", [])}:
        raise SystemExit(
            "RUNTIME_ARTIFACT_MANIFEST_JSON 이 이미 설정되어 있고 mgr01 아티팩트가 없다. "
            "값을 비우면 시연용 manifest 를 만든다."
        )
    return target


def other_due_runs(conn_factory: Callable[[], Any]) -> int:
    """mgr01이 아닌 실행 대상 run 수(전체 테넌트). claim 조건은 `PostgresRunQueue`와 같다."""
    from src.infrastructure.kernel.run_queue import CLAIMABLE_STATES

    with conn_factory() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM graph_runs WHERE status = ANY(%s) "
            "AND execution_mode = 'live' AND stop_requested_at IS NULL "
            "AND capability <> 'mgr01'",
            (list(CLAIMABLE_STATES),),
        )
        row = cur.fetchone()
    return int(row[0]) if row else 0


def _only_manager_runs(*_args: object, **_kwargs: object) -> Any:
    raise NotManagerRun("manager demo tick drives mgr01 runs only")


def build_manager_demo_tick(
    env: dict[str, str] | None = None,
    *,
    gateway: Any | None = None,
    worker_id: str = "manager-demo-tick",
) -> Callable[[], dict[str, object]]:
    """`test_manager_message_tick_e2e_pg._start_worker`와 같은 조립으로 tick 1회 함수를 만든다.

    `env`는 운영 거부 판정에만 쓴다. 조립은 `enable_manager_demo()`가 채운 `os.environ`을 읽는다.
    """
    refuse_in_production(env)
    from src.application.run_context import RunContextResolver
    from src.infrastructure.composition import config, parts
    from src.infrastructure.composition.runtime import (
        build_active_runtime_tracer,
        build_agent_tick_driver,
        build_manager_message_runtime,
        build_tick_runtime,
    )
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.observability.otel_exporter import OtelTraceExporter

    app_dsn = config.state_db_dsn()
    maintenance_dsn = os.environ.get("MANAGER_MESSAGE_MAINTENANCE_DSN", "").strip()
    if not app_dsn or not maintenance_dsn:
        raise SystemExit("상태 DB 와 유지보수 DSN 이 없다. enable_manager_demo() 를 먼저 호출한다.")
    app_factory = config._conn_factory(app_dsn)
    admin_factory = config._conn_factory(maintenance_dsn)
    artifacts = parts.build_runtime_artifact_resolver()
    exporter = OtelTraceExporter(tracer=None)
    tracer = build_active_runtime_tracer(app_factory, trace_exporter=exporter)
    if urlsplit(app_dsn).path == "/storeos_dev_plan70_e2e":
        from scripts.dev.manager_plan70_demo import Plan70DemoGateway, guard_plan70_dsn

        guard_plan70_dsn(app_dsn)
        guard_plan70_dsn(maintenance_dsn)
        demo_gateway = gateway if gateway is not None else Plan70DemoGateway(env)
    else:
        demo_gateway = gateway if gateway is not None else ManagerDemoGateway(env)
    manager = build_manager_message_runtime(
        app_factory,
        artifacts=artifacts,
        mcp_runtime=None,
        gateway=demo_gateway,
        worker_id=worker_id,
        tracer=tracer,
    )
    if manager is None:
        raise SystemExit(
            "매니저 메시지 runtime 을 조립하지 못했다. 위 경고 로그가 빠진 설정을 알려 준다."
        )
    driver = build_agent_tick_driver(
        resolve_context=RunContextResolver(
            run_store=PostgresRunStateStore(app_factory),
            staged_admission=manager.staged_admission,
        ).resolve,
        approvals=None,
        gateway=demo_gateway,
        instruction_for=_only_manager_runs,
        checkpointer_for=_only_manager_runs,
        prepared_decision_for=_only_manager_runs,
        kernel_tools_for=_only_manager_runs,
        manager_intake_for=manager.intake_for,
        manager_plan_for=manager.plan_for,
        manager_recheck_for=manager.recheck_for,
        manager_reassess_for=manager.reassess_for,
        manager_agent_for=manager.agent_for,
        tracer=tracer,
    )
    runner = build_tick_runtime(
        app_factory=app_factory,
        admin_factory=admin_factory,
        driver=driver,
        worker_id=worker_id,
        artifact_resolver=artifacts,
        manager_messages=manager,
        trace_exporter=exporter,
        runtime_tracer=tracer,
    )
    if runner is None:
        raise SystemExit("tick runtime 을 조립하지 못했다(상태 DB 미설정).")

    def tick() -> dict[str, object]:
        pending = other_due_runs(admin_factory)
        if pending:
            raise OtherRunsPending(
                f"mgr01 이 아닌 실행 대상 run 이 {pending}건 있다. 시연 tick 은 그 run 을 실패로 "
                "기록할 수 있으므로 실행하지 않는다. reset_demo_runs.py 로 정리하거나 일반 "
                "/tick 으로 처리한 뒤 다시 실행한다."
            )
        return runner()

    return tick


def _require_local_dev_database(app_dsn: str | None) -> None:
    name = urlsplit(app_dsn or "").path.lstrip("/")
    if name == "storeos_dev_plan70_e2e":
        from scripts.dev.manager_plan70_demo import guard_plan70_dsn

        guard_plan70_dsn(app_dsn or "")
        return
    if name not in LOCAL_DEV_DATABASES:
        raise SystemExit(
            f"거부: 상태 DB {name!r} 는 로컬 dev DB 가 아니다(허용: {sorted(LOCAL_DEV_DATABASES)})."
        )


_SUMMARY_KEYS = (
    "manager_message_outcomes",
    "manager_message_errors",
    "advanced",
    "completed",
    "quota_denied",
    "failed",
    "retry_scheduled",
    "errors",
)


def _summary(report: dict[str, object]) -> dict[str, object]:
    return {key: report.get(key) for key in _SUMMARY_KEYS}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PLAN68 M1 로컬 텍스트 시연(고정 모델)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("api", help="매니저 대화·검토 API 를 연 dev API 를 실행한다")
    tick_parser = commands.add_parser("tick", help="매니저 메시지 tick 을 실행한다")
    tick_parser.add_argument("--loop", type=float, default=0.0, help="반복 간격(초). 0이면 1회")
    tick_parser.add_argument("--count", type=int, default=0, help="반복 횟수 상한. 0이면 무제한")
    args = parser.parse_args(argv)

    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    enable_manager_demo()
    from src.infrastructure.composition import config

    _require_local_dev_database(config.state_db_dsn())
    print(f"[고정 모델] {FIXED_MODEL_NOTICE}")
    if args.command == "api":
        if urlsplit(config.state_db_dsn() or "").path == "/storeos_dev_plan70_e2e":
            import uvicorn
            from scripts.dev.manager_plan70_demo import build_plan70_demo_app

            uvicorn.run(
                build_plan70_demo_app(),
                host="127.0.0.1",
                port=int(os.environ.get("LOCAL_DEV_API_PORT", "8120")),
                log_level="warning",
            )
            return 0
        from scripts.dev import run_local_dev_api

        return run_local_dev_api.main()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    tick = build_manager_demo_tick()
    runs = 0
    try:
        while True:
            report = tick()
            runs += 1
            print(json.dumps(_summary(report), ensure_ascii=False, default=str))
            if args.loop <= 0 or (args.count and runs >= args.count):
                return 0
            time.sleep(args.loop)
    finally:
        # 풀을 닫지 않으면 종료 시 풀 스레드마다 5초씩 기다린다(실측: 8개, 40초).
        config.close_connection_pools()


if __name__ == "__main__":
    raise SystemExit(main())
