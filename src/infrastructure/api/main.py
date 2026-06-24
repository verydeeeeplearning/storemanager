"""api 컨테이너 ASGI 앱 — PLAN_34 A.2 (`src.infrastructure.api.main:app`).

`/healthz`(liveness)·`/readyz`(readiness)를 기존 결정론 계약(`deploy.contracts`)에 위임한다.
실제 외부 어댑터(Supabase·checkpointer·ModelGateway·KP DB) probe는 어댑터 배선 시
composition root에서 `readiness_probe`로 주입한다 — 그 전까지는 liveness 수준 readiness.
/tick(자율 루프 구동)은 DB-queue/그래프 드라이버가 필요하므로 PLAN_34 Phase 3에서 추가한다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from fastapi import FastAPI, Response

from src.infrastructure.composition import build_readiness_probe
from src.infrastructure.deploy.contracts import (
    DependencyStatus,
    ProbeResult,
    healthz,
    readyz,
)

ReadinessProbe = Callable[[], Sequence[DependencyStatus]]


def _body(result: ProbeResult) -> dict[str, object]:
    return {
        "status": result.status,
        "checked": list(result.checked_dependencies),
        "failed": list(result.failed_dependencies),
    }


def create_app(readiness_probe: ReadinessProbe | None = None) -> FastAPI:
    if readiness_probe is None:
        readiness_probe = build_readiness_probe()
    app = FastAPI(title="Store OS API", version="0.1.0")
    app.state.accepting_traffic = True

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

    return app


app = create_app()
