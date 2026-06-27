"""api 컨테이너 ASGI 앱 — PLAN_34 A.2 (`src.infrastructure.api.main:app`).

`/healthz`(liveness)·`/readyz`(readiness)를 기존 결정론 계약(`deploy.contracts`)에 위임한다.
실제 외부 어댑터(Supabase·checkpointer·ModelGateway·KP DB) probe는 어댑터 배선 시
composition root에서 `readiness_probe`로 주입한다 — 그 전까지는 liveness 수준 readiness.
`POST /tick`(자율 루프 구동 — PLAN_34 §3.2)은 Cloud Scheduler가 주기 호출한다. tick_runner는
composition root에서 주입하며 미설정(개발·DB 없음)이면 503(not configured). 멱등은 run_tick이 보장.
"""

from __future__ import annotations

import hmac
import logging
import signal
import time
from collections.abc import Callable, Sequence
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from src.infrastructure.composition import (
    build_readiness_probe,
    build_tick_auth_secret,
    build_tick_runtime,
    build_trace_exporter,
)
from src.infrastructure.deploy.contracts import (
    DependencyStatus,
    ProbeResult,
    healthz,
    readyz,
)

_log = logging.getLogger("storeos.api")

ReadinessProbe = Callable[[], Sequence[DependencyStatus]]
TickRunner = Callable[[], dict[str, Any]]


def _body(result: ProbeResult) -> dict[str, object]:
    return {
        "status": result.status,
        "checked": list(result.checked_dependencies),
        "failed": list(result.failed_dependencies),
    }


def _install_drain_handler(app: FastAPI, trace_exporter: Any) -> None:
    """SIGTERM → accepting_traffic=False + trace span drain (graceful drain, PLAN_34 §3.5).

    신규 트래픽·claim 중단 후, BatchSpanProcessor 버퍼를 force_flush/shutdown으로 비운다(감사
    otel-flush: scale-to-zero에 trailing span 유실 방지). drain은 어떤 실패에도 종료를 막지 않는다.
    """

    def _drain(*_: object) -> None:
        app.state.accepting_traffic = False
        try:
            trace_exporter.force_flush()
            trace_exporter.shutdown()
        except Exception as exc:  # noqa: BLE001 — drain은 flush 실패로도 종료를 차단하지 않는다
            _log.warning("trace drain flush 실패(무시): %s", exc)

    app.state._drain = _drain  # 테스트/명시 호출용
    try:
        signal.signal(signal.SIGTERM, _drain)
    except (ValueError, OSError):
        pass  # 비-메인 스레드(테스트 등)에서는 시그널 등록 불가 — 무시.


def create_app(
    readiness_probe: ReadinessProbe | None = None,
    tick_runner: TickRunner | None = None,
    trace_exporter: Any | None = None,
    tick_secret: str | None = None,
) -> FastAPI:
    if readiness_probe is None:
        readiness_probe = build_readiness_probe()
    if tick_runner is None:
        tick_runner = build_tick_runtime()  # None이면 /tick 503(미설정)
    if trace_exporter is None:
        trace_exporter = build_trace_exporter()
    app = FastAPI(title="Store OS API", version="0.1.0")
    app.state.accepting_traffic = True
    app.state.trace_exporter = trace_exporter
    _install_drain_handler(app, trace_exporter)

    @app.middleware("http")
    async def _access_log(request: Request, call_next: Any) -> Any:
        # method/path/status/duration만 — Authorization 등 헤더·바디는 절대 로깅하지 않는다.
        start = time.monotonic()
        response = await call_next(request)
        _log.info(
            "access method=%s path=%s status=%s dur_ms=%d",
            request.method, request.url.path, response.status_code,
            int((time.monotonic() - start) * 1000),
        )
        return response

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        # 내부 traceback/메시지는 절대 응답에 노출하지 않고 server-side로만 로깅(safe 500).
        _log.exception("unhandled error: %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500, content={"status": "error", "detail": "internal_error"}
        )

    @app.get("/healthz")
    def _liveness(response: Response) -> dict[str, object]:
        result = healthz()
        response.status_code = result.status_code
        return _body(result)

    @app.get("/readyz")
    def _readiness(response: Response) -> dict[str, object]:
        result = readyz(
            list(readiness_probe()),
            accepting_traffic=bool(app.state.accepting_traffic),
        )
        response.status_code = result.status_code
        return _body(result)

    @app.post("/tick")
    def _tick(request: Request, response: Response) -> dict[str, object]:
        # app-level 인증(defense-in-depth, IAM/OIDC 위) — drain/config보다 先(익명 상태누설 금지).
        # tick_secret=None이면 dev open(하위호환). compare_digest로 timing-safe 비교.
        if tick_secret is not None:
            auth = request.headers.get("Authorization", "")
            token = auth[7:] if auth.startswith("Bearer ") else ""
            if not hmac.compare_digest(token, tick_secret):
                response.status_code = 401
                return {"status": "unauthorized"}
        # drain 중이면 새 claim 금지(graceful drain — 진행 중 run은 다음 인스턴스가 resume).
        if not app.state.accepting_traffic:
            response.status_code = 503
            return {"status": "draining"}
        if tick_runner is None:
            response.status_code = 503
            return {"status": "tick_not_configured"}
        result = tick_runner()
        if result.get("errors"):
            response.status_code = 500
            return {**result, "status": "tick_errors"}
        return {**result, "status": "ok"}

    return app


app = create_app(tick_secret=build_tick_auth_secret())
