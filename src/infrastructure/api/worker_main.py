"""worker 서비스 진입점 (PLAN_62 Phase 3 · D62-04).

## 무엇이 여기 있고 무엇이 없는가

**있다** `/healthz` · `/readyz` · `/tick` 셋뿐이다.

**없다** 제품 라우터 30종. 이 프로세스는 사용자 요청을 받지 않는다.

## 🔴 왜 `create_app` 을 부르지 않는가 (이유가 둘이다)

**첫째, 부하 격리.** `/tick` 이 api 와 같은 프로세스에 있으면 자율 실행 루프와 사용자 요청이
같은 CPU·메모리·동시성 예산을 나눈다. 에이전트 tick 하나가 길어지면 대시보드 요청이 같은
인스턴스에서 대기하고, api 의 `max=20` 확장이 두 부하에 함께 반응한다. 그것이 D62-04 의 동기다.

**둘째, 조립 표면.** `create_app` 은 제품 서비스 30여 개를 **먼저 조립한다.** 그 안에
`build_onboarding_service` 가 있고, 그것이 `build_payment_gateway_adapter` 를 무조건 부른다.
등록된 결제 벤더 전송이 0건인 지금, `APP_ENV=prod` 에서 그 경로는 `RuntimeError` 로 죽는다.

🥇 **그래서 이 얇은 앱은 벤더 결정 전에도 prod 에서 뜬다.** 워커 진입점 4개가 `create_app` 을
부르지 않아 오늘도 도는 것과 같은 이유다(PLAN_62 G-08). 결제 벤더는 사람 결정이므로, 그것을
기다리는 동안 자율 루프 경로 전체를 실제 운영 환경에서 검증할 수 있다.

⚠️ **그러므로 여기에 제품 서비스를 하나라도 끌어들이면 그 성질이 사라진다.** 편의를 위해
`create_app` 을 재사용하고 싶어지는 자리인데, 그렇게 하면 worker 도 벤더 결정을 기다리게 된다.

## 이미지는 api 와 공유한다

🔒 별도 이미지를 만들지 않는다. `compute_executable_digest` 가 `src/` 트리 전체와
`deploy/api/Dockerfile` 자신을 해시하므로(PLAN_62 G-09), 이미지가 갈라지면 digest 가 갈라지고
run 생성이 거부된다. 그 증상은 원인을 닮지 않는다.

배포는 같은 이미지에 명령만 덮어쓴다. Cloud Run Job 9종이 이미 쓰는 방식과 같다:

    uvicorn src.infrastructure.api.worker_main:app --host 0.0.0.0 --port 8080
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Request, Response

from src.infrastructure.api.internal_surface import (
    install_drain_handler,
    install_health_routes,
    install_request_hardening,
    make_internal_authorizer,
)
from src.infrastructure.composition import (
    build_readiness_probe,
    build_remote_sandbox_from_env,
    build_runtime_artifact_resolver,
    build_runtime_live_dependency_probes,
    build_secure_mcp_runtime_from_env,
    build_tick_auth_secret,
    build_tick_runtime,
    build_tick_token_verifier,
    build_trace_exporter,
    trace_sink_ready,
)
from src.infrastructure.observability.failure_signals import (
    emit_tick_completed,
    emit_tick_failure,
)
from src.infrastructure.observability.json_formatter import configure_json_logging

_log = logging.getLogger(__name__)

TickRunner = Callable[[], dict[str, object]]


def create_worker_app(
    readiness_probe: Callable[[], Any] | None = None,
    tick_runner: TickRunner | None = None,
    trace_exporter: Any | None = None,
    tick_secret: str | None = None,
    tick_token_verifier: Callable[[str], bool] | None = None,
    mcp_runtime: Any | None = None,
    sandbox_runtime: Any | None = None,
    runtime_artifact_resolver: Any | None = None,
) -> FastAPI:
    """자율 실행 루프만 서비스하는 앱을 만든다."""
    if tick_secret is not None and tick_token_verifier is not None:
        raise ValueError("configure exactly one /tick authentication mechanism")

    if runtime_artifact_resolver is None:
        runtime_artifact_resolver = build_runtime_artifact_resolver()
    if trace_exporter is None:
        trace_exporter = build_trace_exporter()
    if mcp_runtime is None:
        mcp_runtime = build_secure_mcp_runtime_from_env()
    if sandbox_runtime is None:
        sandbox_runtime = build_remote_sandbox_from_env()
    if readiness_probe is None:
        live_probes = build_runtime_live_dependency_probes(
            mcp_runtime=mcp_runtime,
            sandbox_runtime=sandbox_runtime,
        )
        # 🔑 `trace_sink_configured` 를 빠뜨리면 readiness 가 `configured_unverified` 까지만
        #    보고 **조용한 401 이 초록으로 통과한다**. 배달 증거는 `export()` 의 반환값이
        #    아니라 이 카운터뿐이다(`[[true-return-value-is-not-delivery]]`).
        #    ⚠️ api 와 같은 인자로 만들어야 한다. 한쪽만 느슨해지면 그 차이는 평상시에
        #    아무 증상도 내지 않는다.
        _sink = trace_exporter
        readiness_probe = build_readiness_probe(
            runtime_artifact_resolver=runtime_artifact_resolver,
            outbox_dispatcher_configured=(
                None if live_probes is None else live_probes.outbox_ready
            ),
            mcp_runtime_configured=(None if live_probes is None else live_probes.mcp_ready),
            sandbox_runtime_configured=(None if live_probes is None else live_probes.sandbox_ready),
            trace_sink_configured=lambda: trace_sink_ready(getattr(_sink, "export_counts", None)),
        )
    if tick_runner is None:
        tick_runner = build_tick_runtime(
            mcp_runtime=mcp_runtime,
            sandbox_runtime=sandbox_runtime,
            trace_exporter=trace_exporter,
            artifact_resolver=runtime_artifact_resolver,
        )

    app = FastAPI(title="Store OS Worker", version="0.1.0")
    app.state.accepting_traffic = True
    app.state.trace_exporter = trace_exporter
    app.state.mcp_runtime = mcp_runtime
    app.state.sandbox_runtime = sandbox_runtime
    app.state.runtime_artifact_resolver = runtime_artifact_resolver
    install_drain_handler(app, trace_exporter)
    # 🔴 worker 도 외부에서 도달 가능한 HTTP 표면이다. 이것을 빠뜨리면 `/tick` 의 처리되지
    #    않은 예외가 traceback 을 응답에 싣는다(처음 구현에서 실제로 그랬다).
    install_request_hardening(app, logger=_log)

    authorized = make_internal_authorizer(tick_secret, tick_token_verifier)
    install_health_routes(app, readiness_probe=readiness_probe, authorized=authorized)

    @app.post("/tick")
    def _tick(request: Request, response: Response) -> dict[str, object]:
        # 🔒 순서가 계약이다. 인증이 드레인·설정 확인보다 **먼저** 온다. 익명 호출자에게
        #    "지금 드레인 중" 이나 "tick 미설정" 같은 상태를 흘리지 않기 위해서다.
        if not authorized(request):
            response.status_code = 401
            return {"status": "unauthorized"}
        # 드레인 중에는 새 claim 을 하지 않는다. 진행 중인 run 은 다음 인스턴스가 resume 한다.
        if not app.state.accepting_traffic:
            response.status_code = 503
            return {"status": "draining"}
        if tick_runner is None:
            response.status_code = 503
            return {"status": "tick_not_configured"}
        result = tick_runner()
        driver_kind = result.get("driver_kind")
        # ⚠️ `tick_runner` 의 반환은 `dict[str, object]` 라 `errors` 의 정적 타입이 `object` 다.
        #    좁히지 않고 `len()` 을 부르면 런타임에만 터진다.
        raw_errors = result.get("errors")
        errors: list[object] = list(raw_errors) if isinstance(raw_errors, list | tuple) else []
        if errors:
            emit_tick_failure(
                _log,
                errors=errors,
                driver_kind=str(driver_kind) if driver_kind else None,
            )
            response.status_code = 500
            return {**result, "status": "tick_errors"}
        # 🔴 **성공 회차도 남긴다.** 멈춘 tick 은 아무 로그도 내지 않으므로, 실패를 세는
        #    지표로는 그것을 잡을 수 없다. 알림은 이 신호의 **부재**에 걸린다.
        emit_tick_completed(_log, driver_kind=str(driver_kind) if driver_kind else None)
        return {**result, "status": "ok"}

    return app


# ⚠️ `main.py` 와 같은 이유로 여기서 `.env` 를 로드하지 않는다. 이 모듈은 uvicorn 진입점이면서
#    테스트가 `create_worker_app` 을 쓰려고 import 하는 모듈이기도 하다. 모듈 수준 로딩은
#    import 부수효과라서 테스트 프로세스의 env 를 오염시킨다.
#
# 🔒 로깅 설정은 **`create_worker_app` 이 아니라 여기**서 한다. root 로거를 바꾸는 것은
#    프로세스 전역 부수효과라, 앱 팩토리 안에 두면 그 팩토리를 부르는 테스트가 서로의
#    로깅을 갈아엎는다. 진입점에서만 한 번 부른다.
configure_json_logging(service="storeos-worker")
app = create_worker_app(
    tick_secret=build_tick_auth_secret(),
    tick_token_verifier=build_tick_token_verifier(),
)
