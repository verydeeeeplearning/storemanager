"""api 컨테이너 ASGI 앱 — PLAN_34 A.2 (`src.infrastructure.api.main:app`).

`/healthz`(liveness)·`/readyz`(readiness)를 기존 결정론 계약(`deploy.contracts`)에 위임한다.
실제 외부 어댑터(Supabase·checkpointer·ModelGateway·KP DB) probe는 어댑터 배선 시
composition root에서 `readiness_probe`로 주입한다 — 그 전까지는 liveness 수준 readiness.
`POST /tick`(자율 루프 구동 — PLAN_34 §3.2)은 Cloud Scheduler가 주기 호출한다. tick_runner는
composition root에서 주입하며 미설정(개발·DB 없음)이면 503(not configured). 멱등은 run_tick이 보장.
"""

from __future__ import annotations

import signal
from collections.abc import Callable, Sequence
from typing import Any

from fastapi import FastAPI, Response

from src.infrastructure.composition import build_readiness_probe, build_tick_runtime
from src.infrastructure.deploy.contracts import (
    DependencyStatus,
    ProbeResult,
    healthz,
    readyz,
)

ReadinessProbe = Callable[[], Sequence[DependencyStatus]]
TickRunner = Callable[[], dict[str, Any]]


def _body(result: ProbeResult) -> dict[str, object]:
    return {
        "status": result.status,
        "checked": list(result.checked_dependencies),
        "failed": list(result.failed_dependencies),
    }


def _install_drain_handler(app: FastAPI) -> None:
    """SIGTERM → accepting_traffic=False (graceful drain, PLAN_34 §3.5). 신규 트래픽·claim 중단."""

    def _drain(*_: object) -> None:
        app.state.accepting_traffic = False

    try:
        signal.signal(signal.SIGTERM, _drain)
    except (ValueError, OSError):
        pass  # 비-메인 스레드(테스트 등)에서는 시그널 등록 불가 — 무시.


def create_app(
    readiness_probe: ReadinessProbe | None = None,
    tick_runner: TickRunner | None = None,
) -> FastAPI:
    if readiness_probe is None:
        readiness_probe = build_readiness_probe()
    if tick_runner is None:
        tick_runner = build_tick_runtime()  # None이면 /tick 503(미설정)
    app = FastAPI(title="Store OS API", version="0.1.0")
    app.state.accepting_traffic = True
    _install_drain_handler(app)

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
    def _tick(response: Response) -> dict[str, object]:
        # drain 중이면 새 claim 금지(graceful drain — 진행 중 run은 다음 인스턴스가 resume).
        if not app.state.accepting_traffic:
            response.status_code = 503
            return {"status": "draining"}
        if tick_runner is None:
            response.status_code = 503
            return {"status": "tick_not_configured"}
        return {"status": "ok", **tick_runner()}

    return app


app = create_app()
