"""api 인입 하드닝 — 안전한 500 + 접근로그(시크릿 미노출) + prod 테스트표면 가드 (PLAN_38 R7)."""

import logging

from fastapi.testclient import TestClient
from src.infrastructure.api.main import create_app
from src.infrastructure.api.worker_main import create_worker_app


def _boom_runner() -> dict:
    raise RuntimeError("boom-secret-internal")


def test_unhandled_exception_returns_safe_500():
    client = TestClient(
        create_worker_app(readiness_probe=lambda: [], tick_runner=_boom_runner, tick_secret=None),
        raise_server_exceptions=False,
    )
    resp = client.post("/tick")
    assert resp.status_code == 500
    assert resp.json() == {"status": "error", "detail": "internal_error"}
    body = resp.text
    assert "boom-secret-internal" not in body  # 내부 메시지 비노출
    assert "RuntimeError" not in body
    assert "Traceback" not in body


def test_exception_logged_serverside(caplog):
    client = TestClient(
        create_worker_app(readiness_probe=lambda: [], tick_runner=_boom_runner, tick_secret=None),
        raise_server_exceptions=False,
    )
    with caplog.at_level(logging.ERROR):
        client.post("/tick")
    assert any(r.levelno == logging.ERROR for r in caplog.records)  # server-side 로깅


def test_access_log_emitted_without_secret(caplog):
    client = TestClient(create_app(readiness_probe=lambda: []))
    with caplog.at_level(logging.INFO):
        client.get("/healthz", headers={"Authorization": "Bearer top-secret-token"})
    msgs = " ".join(r.getMessage() for r in caplog.records)
    assert "/healthz" in msgs  # method/path/status 접근로그
    assert "top-secret-token" not in msgs  # Authorization 미로깅


_FORBIDDEN_PREFIXES = ("/api/test", "/system", "/debug", "/internal/test")


def _surface_paths(app) -> list[str]:
    """앱이 **실제로 여는** 경로 전부.

    🔴 **`app.routes` 를 쓰면 안 된다** (실측 2026-08-27, PLAN_60 P0.3).
       이 앱은 라우터를 `include_router` 로 붙이므로 `app.routes` 에는 `_IncludedRouter`
       객체가 들어가고 **그것들에는 `.path` 가 없다**. 그래서 `getattr(r, "path", "")` 는
       조용히 빈 문자열을 돌려주고, 그 라우터 **안의** 경로는 한 번도 검사되지 않았다.

       측정: `app.routes` 32개(그중 21개가 `.path` 없는 `_IncludedRouter`) vs
       `openapi()["paths"]` **195개** → 이 센서는 **188개(96%)에 눈이 멀어 있었다.**

    🔒 정본은 `app.openapi()` 다 — 이 레포가 이미 배운 것이고
       (`[[grep-shaped-conclusions]]`: *"FastAPI 라우트 정본은 `app.openapi()`"*),
       그 교훈이 **이 파일에는 적용되지 않은 채** 남아 있었다.

    ⚠️ openapi 스키마에는 `include_in_schema=False` 인 라우트가 안 실린다. 그런 라우트도
       표면이므로 `app.routes` 를 재귀로 훑어 **합집합**을 쓴다 — 둘 중 하나만 보면
       각각 다른 방식으로 눈이 먼다.
    """
    paths: set[str] = set(app.openapi().get("paths", {}))

    def walk(routes) -> None:
        for route in routes:
            path = getattr(route, "path", None)
            if isinstance(path, str) and path:
                paths.add(path)
            # `include_router` 가 만든 래퍼는 자식을 `.routes` 로 들고 있다
            walk(getattr(route, "routes", ()) or ())

    walk(app.routes)
    return sorted(paths)


def test_no_debug_or_test_routes_mounted():
    """디버그/테스트 표면이 앱에 마운트되지 않는다 (env-독립 회귀 가드)."""
    app = create_app(readiness_probe=lambda: [])
    leaked = [p for p in _surface_paths(app) if p.startswith(_FORBIDDEN_PREFIXES)]
    assert leaked == [], f"디버그/테스트 라우트가 표면에 노출됨: {leaked}"


def test_the_surface_scan_actually_sees_the_routers():
    """🔒 **양성 대조** — 위 검사가 무엇을 세고 있는지 확인한다.

    `leaked == []` 는 *"금지 라우트가 없다"* 로도, *"아무것도 안 봤다"* 로도 참이다.
    실제로 이 센서는 두 번째 이유로 몇 달 동안 초록이었다
    (`[[register-gaps-as-sensors]]`: 열거 0건이면 전부 공허).

    ⚠️ 하한을 **실측치(195)에 맞추면 머지 소음**이 되고, 1 로 두면 아무것도 막지 못한다.
       라우터 하나가 통째로 빠지면 걸릴 만큼만 잡는다.
    """
    app = create_app(readiness_probe=lambda: [])
    paths = _surface_paths(app)
    assert len(paths) >= 100, (
        f"표면 경로를 {len(paths)}개만 봤다 — `app.routes` 만 보던 시절이 {32}개였다. "
        "스캔이 라우터 안으로 못 들어가고 있다."
    )
    # 실재하는 것을 실제로 집는가 — 세 층에서 하나씩
    assert "/healthz" in paths, "앱 자신의 라우트를 못 본다"
    assert any(p.startswith("/v1/") for p in paths), "include_router 로 붙은 라우트를 못 본다"
    assert any("{" in p for p in paths), "경로 파라미터가 있는 라우트를 못 본다"
