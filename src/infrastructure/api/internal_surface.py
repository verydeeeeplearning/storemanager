"""api 와 worker 가 함께 쓰는 운영 표면 (PLAN_62 Phase 3 · D62-04).

## 왜 이 모듈이 생겼는가

`/tick` 이 api 서비스에서 worker 서비스로 옮겨 가면서(D62-04) 프로세스가 둘이 됐다. 둘 다
드레인·내부 인증·생존 확인이 필요한데, 각자 구현하면 **두 사본이 조용히 갈린다.** 인증이
갈리는 것은 특히 나쁘다. 한쪽만 느슨해져도 자율 루프를 외부에서 발화시킬 수 있고, 그 차이는
평상시에 아무 증상도 내지 않는다.

🔒 그래서 인증·드레인·생존 확인의 구현은 **여기 하나뿐**이다. 두 진입점이 이것을 부른다.

## 무엇이 여기 없는가

`/tick` 라우트 자체는 여기 없다. worker 만 그것을 가지므로 공유할 이유가 없고, 공유 위치에
두면 api 가 실수로 마운트할 여지가 생긴다. 라우트가 한 곳에만 있는 것이 그 자체로 계약이다.
"""

from __future__ import annotations

import hmac
import logging
import signal
import time
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from src.infrastructure.app_env import is_prod
from src.infrastructure.deploy.contracts import ProbeResult, healthz, readyz

_log = logging.getLogger(__name__)

InternalAuthorizer = Callable[[Request], bool]


def probe_body(result: ProbeResult) -> dict[str, object]:
    """생존·준비 응답의 공통 형태."""
    return {
        "status": result.status,
        "checked": list(result.checked_dependencies),
        "failed": list(result.failed_dependencies),
    }


def install_drain_handler(app: FastAPI, trace_exporter: Any) -> None:
    """SIGTERM → accepting_traffic=False + trace span drain (graceful drain, PLAN_34 §3.5).

    신규 트래픽과 claim 을 중단한 뒤 BatchSpanProcessor 버퍼를 force_flush/shutdown 으로
    비운다(scale-to-zero 에서 trailing span 이 유실되는 것을 막는다). 드레인은 어떤 실패에도
    종료를 막지 않는다.

    ⚠️ 커넥션 풀을 닫는 것은 span flush **뒤**다. flush 가 커넥션을 쓸 수 있다(PLAN_51 Phase 2).
    """

    def _drain(*_: object) -> None:
        app.state.accepting_traffic = False
        try:
            trace_exporter.force_flush()
            trace_exporter.shutdown()
        except Exception as exc:  # noqa: BLE001 (드레인은 flush 실패로도 종료를 차단하지 않는다)
            _log.warning("trace drain flush 실패(무시): %s", exc)
        from src.infrastructure.composition import close_connection_pools

        close_connection_pools()

    app.state._drain = _drain  # 테스트·명시 호출용
    try:
        signal.signal(signal.SIGTERM, _drain)
    except (ValueError, OSError):
        pass  # 비-메인 스레드(테스트 등)에서는 시그널 등록 불가.


def make_internal_authorizer(
    tick_secret: str | None,
    tick_token_verifier: Callable[[str], bool] | None,
) -> InternalAuthorizer:
    """내부 호출(`/readyz`·`/tick`) 인증기를 만든다.

    🔒 **prod 에서 인증 수단이 없으면 무조건 거부한다.** dev 에서만 열린다. 조립 시점의
    가드(`TICK_SHARED_SECRET` 강제)와 요청 시점의 가드를 이중으로 두는 설계다(진단 #11).

    ⚠️ 두 수단을 동시에 주는 것은 호출자가 막는다. 여기서 한 번 더 막으면 어느 쪽이 정본인지
    모호해진다.
    """

    def authorized(request: Request) -> bool:
        if tick_secret is None and tick_token_verifier is None:
            return not is_prod()
        authorization = request.headers.get("Authorization", "")
        token = authorization[7:] if authorization.startswith("Bearer ") else ""
        if tick_secret is not None:
            return hmac.compare_digest(token, tick_secret)
        try:
            return bool(tick_token_verifier and tick_token_verifier(token))
        except Exception:  # noqa: BLE001 -- 인증은 fail-closed 다
            return False

    return authorized


def install_request_hardening(app: FastAPI, *, logger: logging.Logger) -> None:
    """접근 로그와 안전한 500 을 붙인다.

    🔴 **이것이 없으면 처리되지 않은 예외가 traceback 을 응답에 싣는다.** worker 도 외부에서
    도달 가능한 HTTP 표면이므로 api 와 같은 규율이 필요하다. 처음에 worker 를 만들 때 이
    두 가지를 빠뜨렸고, 그 상태에서는 `/tick` 하나가 내부 메시지를 그대로 흘렸다.

    🔒 접근 로그는 method·path·status·소요시간만 남긴다. Authorization 헤더와 바디는
    **절대 로깅하지 않는다.** 그렇게 하면 시크릿이 로그 싱크로 흘러 들어간다.
    """

    @app.middleware("http")
    async def _access_log(request: Request, call_next: Any) -> Any:
        start = time.monotonic()
        response = await call_next(request)
        # 🔴 **이 줄은 2026-09-03 까지 한 번도 나온 적이 없었다** (PLAN_62 Phase 4 실측).
        #    root 로거가 WARNING 이고 핸들러가 0개였으며, uvicorn 은 자기 로거 셋만
        #    설정하고 root 를 건드리지 않는다. 지금은 `configure_json_logging` 이 켠다.
        # 🔒 method·path·status·소요시간만 남긴다. 값은 구조화 필드로 나가므로 자유
        #    텍스트 패턴 검사를 타지 않는다. 따라서 경로에 든 식별자가 훼손되지 않는다.
        logger.info(
            "access",
            extra={
                "event": "http_access",
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": int((time.monotonic() - start) * 1000),
            },
        )
        return response

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error: %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500, content={"status": "error", "detail": "internal_error"}
        )


def install_health_routes(
    app: FastAPI,
    *,
    readiness_probe: Callable[[], Any],
    authorized: InternalAuthorizer,
) -> None:
    """`/healthz` 와 `/readyz` 를 붙인다.

    🔒 **`/healthz` 는 의존성을 검사하지 않는다.** 프로세스 생존만 본다. 의존성을 검사하면
    DB 가 잠깐 느려질 때 모든 인스턴스가 동시에 불건강으로 판정돼 재시작 폭풍이 난다
    (PLAN_34 §3.4). 그래서 초록이어도 정상이라는 뜻이 아니고, 오류율·tick 정지 알림이
    반드시 함께 있어야 한다.

    `/readyz` 는 인증을 요구한다. 의존성 목록이 익명에게 새면 내부 구조가 노출된다.
    """

    @app.get("/healthz")
    def _liveness(response: Response) -> dict[str, object]:
        result = healthz()
        response.status_code = result.status_code
        return probe_body(result)

    @app.get("/readyz")
    def _readiness(request: Request, response: Response) -> dict[str, object]:
        if not authorized(request):
            response.status_code = 401
            return {"status": "unauthorized"}
        result = readyz(
            list(readiness_probe()),
            accepting_traffic=bool(app.state.accepting_traffic),
        )
        response.status_code = result.status_code
        return probe_body(result)
