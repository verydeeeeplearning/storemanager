"""샌드박스 제어 서비스 진입점 (PLAN_65 Phase 3).

## 무엇이 여기 있고 무엇이 없는가

**있다** 제어 계약의 다섯 엔드포인트와 `/healthz` 뿐이다.

**없다** 제품 라우터 전부. 이 프로세스는 테넌트 데이터에 닿지 않는다. 원장은 전용 역할
`sandbox_control` 로 접속하고, 그 역할은 제품 표에 아무 권한이 없다(마이그레이션 0107).

## 🔴 왜 `api` 에 붙이지 않는가

이 서비스는 **신뢰할 수 없는 코드의 실행을 지휘한다.** 제품 API 와 같은 프로세스에 두면
그 코드가 무언가를 얻었을 때 제품 서비스 계정의 자격증명이 같은 자리에 있다. 경계를
프로세스로 긋는 이유가 그것이다(ops-relay 와 같은 판단, `.infra` D-003).

⚠️ 이미지는 하나를 쓴다. 새 이미지를 만들면 `compute_executable_digest` 가 갈라지고 run
   생성이 거부된다(`infra/terraform/modules/runtime/main.tf` 주석). 그래서 이 모듈도
   `deploy/api/Dockerfile` 이 만든 같은 이미지 안에서 `command`/`args` 로만 갈린다.

## 🔴 조립되지 않은 채로 뜨는 것을 허용하지 않는다

운영에서 제어 자격증명이나 원장 DSN 이 없으면 **조립이 실패한다**. 개발에서는 조립이
`None` 이 되고, 그때 이 앱은 `/healthz` 만 들고 뜬 뒤 제어 경로에 503 을 준다. 404 가
아니라 503 인 이유는 *"그런 경로가 없다"* 와 *"아직 설정되지 않았다"* 가 다른 사실이기
때문이다.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Response

from src.infrastructure.api.internal_surface import (
    install_drain_handler,
    install_request_hardening,
)
from src.infrastructure.deploy.contracts import healthz
from src.infrastructure.observability.json_formatter import configure_json_logging

_log = logging.getLogger(__name__)

#: 🔒 제어 계약이 사는 경로 공간. 조립되지 않았을 때 이 아래 전부에 503 을 건다.
#:    개별 경로를 열거하지 않는 이유는 그 목록이 계약과 따로 낡기 때문이다 - 새 엔드포인트가
#:    생기면 여기 빠뜨린 그 하나만 404 를 주고, 404 는 *"아직 설정되지 않았다"* 가 아니라
#:    *"그런 것은 없다"* 로 읽힌다.
_CONTROL_PATH_SPACE = "/v1/{control_path:path}"


class _NoTraceExporter:
    """이 서비스는 트레이스를 내보내지 않는다.

    🔒 `None` 을 넘기면 드레인이 `AttributeError` 를 잡아 *"flush 실패"* 로 남긴다. 실패가
       아니라 **내보낼 것이 없는 것**이므로, 그 사실을 이름으로 말한다.
    """

    def force_flush(self) -> None:
        return None

    def shutdown(self) -> None:
        return None


def _install_liveness(app: FastAPI) -> None:
    """🔒 `/healthz` 는 의존성을 만지지 않는다. 만지면 재시작이 동시에 몰린다."""

    @app.get("/healthz")
    def _liveness(response: Response) -> dict[str, object]:
        result = healthz()
        response.status_code = result.status_code
        return {"status": result.status}


def _unconfigured_app() -> FastAPI:
    """설정되지 않은 제어 서비스 — 뜨지만 아무것도 실행하지 않는다."""
    app = FastAPI(title="Store OS Sandbox Control (unconfigured)", version="0.0.0")
    app.state.accepting_traffic = True
    install_request_hardening(app, logger=_log)
    _install_liveness(app)

    async def _unconfigured(control_path: str) -> Response:
        _log.error(
            "sandbox control service is not configured",
            extra={"event": "sandbox_control_unconfigured", "path": control_path},
        )
        return Response(
            content='{"error_code":"sandbox_control_unconfigured"}',
            media_type="application/json",
            status_code=503,
        )

    app.add_api_route(_CONTROL_PATH_SPACE, _unconfigured, methods=["GET", "POST", "DELETE"])
    return app


def create_sandbox_control_app(control: FastAPI | None = None) -> FastAPI:
    """제어 서비스 앱을 만든다.

    🔒 조립은 `composition.build_sandbox_control_from_env` 가 한다. 이 모듈이 환경변수를
       직접 읽으면 조립 규약이 두 곳으로 갈린다.
    """
    if control is None:
        from src.infrastructure.composition import build_sandbox_control_from_env

        control = build_sandbox_control_from_env()
    if control is None:
        return _unconfigured_app()

    control.state.accepting_traffic = True
    install_request_hardening(control, logger=_log)
    _install_liveness(control)
    install_drain_handler(control, _NoTraceExporter())
    return control


# 🔒 로깅 설정은 진입점에서만 한다. 앱 팩토리 안에서 하면 테스트가 팩토리를 부를 때마다
#    루트 로거가 바뀐다. 그리고 이것이 없으면 이 서비스는 **한 줄도 남기지 않는다** —
#    침묵은 한가함과 구별되지 않는다.
configure_json_logging(service="storeos-sandbox-control")
app = create_sandbox_control_app()
