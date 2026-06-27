"""api 인입 하드닝 — 안전한 500 + 접근로그(시크릿 미노출) + prod 테스트표면 가드 (PLAN_38 R7)."""
import logging

from fastapi.testclient import TestClient
from src.infrastructure.api.main import create_app


def _boom_runner() -> dict:
    raise RuntimeError("boom-secret-internal")


def test_unhandled_exception_returns_safe_500():
    client = TestClient(
        create_app(readiness_probe=lambda: [], tick_runner=_boom_runner, tick_secret=None),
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
        create_app(readiness_probe=lambda: [], tick_runner=_boom_runner, tick_secret=None),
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


def test_no_debug_or_test_routes_mounted():
    # 회귀 가드(env-독립): 디버그/테스트 표면(/api/test·/system·/debug·/internal/test)이 앱에
    # 마운트되지 않는다. 현재 그런 라우트는 정의돼 있지 않으며, 누군가 추가하면 이 센서가 잡는다.
    # (APP_ENV 분기 마운트가 도입되면 prod 분기를 직접 토글하는 테스트로 강화한다.)
    app = create_app(readiness_probe=lambda: [])
    forbidden = ("/api/test", "/system", "/debug", "/internal/test")
    leaked = [
        path
        for r in app.routes
        if (path := getattr(r, "path", "")).startswith(forbidden)
    ]
    assert leaked == [], f"디버그/테스트 라우트가 표면에 노출됨: {leaked}"
