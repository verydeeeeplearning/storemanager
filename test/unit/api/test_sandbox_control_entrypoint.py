"""샌드박스 제어 서비스 **진입점** (PLAN_65 Phase 3).

## 🔴 이 파일이 재는 것은 계약이 아니라 *"어떻게 뜨는가"* 다

계약 자체는 두 곳에서 이미 잰다. `test/integration/test_sandbox_control_contract.py` 가
성공 경로를 관통시키고, `test/unit/api/test_sandbox_control_service.py` 가 거절 규칙을
잰다. 남은 질문은 그 앱이 **프로세스로 떴을 때** 어떤 모양인가이며, 그 질문은 진입점
모듈만 답할 수 있다.

## 🔴 조립되지 않은 채 뜨는 것이 개발에서는 허용되고 운영에서는 금지된다

두 자세가 다르므로 둘 다 잰다. 개발에서 제어 경로는 503 을 주고, 운영에서는 프로세스가
아예 뜨지 못한다. 그 구분이 무너지는 방향은 한쪽뿐이다 - 운영이 개발처럼 503 으로 뜨면
배포는 성공으로 보이고 헬스체크도 초록인데 도구 실행만 조용히 전부 실패한다. 그 증상은
*"에이전트가 도구를 안 쓴다"* 로 나타나지 배포 실패로 나타나지 않는다
([[wiring-exists-vs-wiring-runs]]).
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from src.domain.interfaces.ports import SandboxLimits
from src.infrastructure.api.sandbox_control import build_sandbox_control_app
from src.infrastructure.api.sandbox_control_main import (
    create_sandbox_control_app,
)
from test.support.sandbox_control_ledger import InMemorySandboxControlLedger

_MODULE = Path("src/infrastructure/api/sandbox_control_main.py")

#: 계약이 실제로 여는 경로 전부. 🔒 목록을 여기 적는 이유는, 조립되지 않은 앱이 이 중
#:    **하나라도** 404 를 주면 그 하나만 *"그런 것은 없다"* 로 읽히기 때문이다.
_CONTRACT_CALLS = (
    ("POST", "/v1/workspaces"),
    ("POST", "/v1/workspaces/ws-1/execute"),
    ("DELETE", "/v1/workspaces/ws-1"),
    ("DELETE", "/v1/workspaces/by-request/req-1"),
    ("GET", "/v1/executions/by-request/req-1"),
    ("POST", "/v1/probes/health"),
    ("POST", "/v1/probes/execution"),
)


def _unconfigured(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """제어 자격증명과 원장 DSN 이 없는 개발 환경."""
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.delenv("SANDBOX_CONTROL_SHARED_SECRET", raising=False)
    monkeypatch.delenv("SANDBOX_CONTROL_DATABASE_URL", raising=False)
    return TestClient(create_sandbox_control_app())


# ---------------------------------------------------------------------------
# 조립되지 않은 자세
# ---------------------------------------------------------------------------


def test_liveness_answers_without_any_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔒 `/healthz` 는 의존성을 만지지 않는다.

    ⚠️ 만지면 원장이 느린 순간에 재시작이 동시에 몰린다. 여기서 그 사실을 재는 방법은
       **아무것도 설정하지 않은 채** 200 이 나오는지 보는 것이다.
    """
    response = _unconfigured(monkeypatch).get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.parametrize(
    ("method", "path"), _CONTRACT_CALLS, ids=[f"{m}:{p}" for m, p in _CONTRACT_CALLS]
)
def test_every_control_path_says_unconfigured_not_missing(
    monkeypatch: pytest.MonkeyPatch, method: str, path: str
) -> None:
    """🚨 **정본 규칙**: 조립되지 않은 제어 경로는 503 이지 404 가 아니다.

    🔴 404 는 *"그런 경로가 없다"* 로 읽힌다. 그 답을 받은 운영자는 클라이언트의 URL 을
       의심하고, 실제 원인인 **미조립**은 어디에도 보이지 않는다. 422 도 같은 이유로
       금지다 - 그것은 *"요청이 잘못됐다"* 는 뜻이며 요청은 잘못되지 않았다.
    """
    response = _unconfigured(monkeypatch).request(method, path, json={})
    assert response.status_code == 503, f"{method} {path} 가 {response.status_code} 를 줬다"
    assert response.json()["error_code"] == "sandbox_control_unconfigured"


def test_production_refuses_to_boot_unconfigured(monkeypatch: pytest.MonkeyPatch) -> None:
    """🚨 **정본 규칙**: 운영에서 미조립은 503 이 아니라 **기동 실패**다.

    🔴 503 으로 뜨면 배포가 성공으로 보이고 `/healthz` 도 초록이다. 그 배포는 도구 실행만
       전부 실패시키는데, 그 실패는 배포 로그가 아니라 며칠 뒤 사용자 불만으로 나타난다.
    """
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv("SANDBOX_CONTROL_SHARED_SECRET", raising=False)
    monkeypatch.delenv("SANDBOX_CONTROL_DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="SANDBOX_CONTROL_SHARED_SECRET"):
        create_sandbox_control_app()


def test_the_unconfigured_process_serves_nothing_but_the_control_space(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🚨 제품 라우터가 이 프로세스에 실려서는 안 된다.

    🔴 이 서비스는 **신뢰할 수 없는 코드의 실행을 지휘한다.** 제품 라우트가 같은 프로세스에
       있으면 그 코드가 무언가를 얻었을 때 테넌트 데이터가 같은 자리에 있다. 경계를
       프로세스로 긋는 이유가 그것이므로, 경로 목록으로 그 경계를 잰다.
    """
    app = _unconfigured(monkeypatch).app
    served = {route.path for route in app.routes if hasattr(route, "path")}
    product = {path for path in served if path.startswith(("/api/", "/v1/runs", "/tick"))}
    assert not product, f"제품 라우트가 제어 프로세스에 실렸다: {sorted(product)}"
    assert "/healthz" in served


# ---------------------------------------------------------------------------
# 조립된 자세
# ---------------------------------------------------------------------------


def _configured_app() -> Any:
    """실 계약 앱 위에 진입점을 씌운다 — 진입점이 계약을 가리지 않는지 보려는 것이다."""
    control = build_sandbox_control_app(
        ledger=InMemorySandboxControlLedger(),
        executor=object(),
        authenticate=lambda token, tenant_id: token == "shared-secret",
        max_limits=SandboxLimits(2000, 1024, 32, 120000, 1048576, 8388608),
        api_version="sandbox.v1",
    )
    return create_sandbox_control_app(control)


def test_the_entry_point_adds_liveness_without_shadowing_the_contract() -> None:
    """🔒 양성 대조. 위 503 규칙만 재면 *"항상 503"* 인 앱도 초록이다.

    ⚠️ 조립된 앱에서는 같은 경로가 계약대로 답해야 한다. 여기서는 인증 없는 호출이므로
       401 이며, 503 이 아니라는 사실이 진입점이 계약을 덮지 않았다는 증거다.
    """
    client = TestClient(_configured_app())
    assert client.get("/healthz").status_code == 200
    refused = client.post("/v1/workspaces", json={})
    assert refused.status_code == 401, f"진입점이 계약을 덮었다: {refused.status_code}"


def test_the_configured_app_accepts_traffic() -> None:
    """드레인 신호가 오기 전까지는 트래픽을 받는 자세여야 한다."""
    assert _configured_app().state.accepting_traffic is True


def test_an_unexpected_failure_does_not_reach_the_caller_as_a_traceback() -> None:
    """🚨 **정본 규칙**: 처리되지 않은 예외가 응답에 내부 사정을 싣지 않는다.

    🔴 이 서비스의 예외 메시지에는 원장 DSN 조각·작업공간 경로·잡 이름이 섞일 수 있다.
       그 값들은 호출자가 알 필요가 없고, 알게 되면 다음 공격의 입력이 된다. 이 규칙을
       세우는 것은 `install_request_hardening` 이며, 진입점이 그것을 붙이는지 여기서 잰다.
    """

    class _ExplodingLedger(InMemorySandboxControlLedger):
        def read(self, *, tenant_id: str, request_id: str) -> Any:
            raise ZeroDivisionError(
                "ledger dsn=postgresql://sandbox_control:hunter2@10.0.0.5:5432/storeos"
            )

    control = build_sandbox_control_app(
        ledger=_ExplodingLedger(),
        executor=object(),
        authenticate=lambda token, tenant_id: True,
        max_limits=SandboxLimits(2000, 1024, 32, 120000, 1048576, 8388608),
        api_version="sandbox.v1",
    )
    client = TestClient(create_sandbox_control_app(control), raise_server_exceptions=False)
    response = client.get(
        "/v1/executions/by-request/req-boom",
        headers={
            "Authorization": "Bearer any",
            "X-StoreOS-Tenant-Id": "tenant-alpha",
            "X-StoreOS-Run-Id": "run-alpha",
            "X-StoreOS-Request-Digest": "sha256:" + "a" * 64,
        },
    )
    assert response.status_code == 500
    body = response.text
    assert "hunter2" not in body and "ZeroDivisionError" not in body, body
    assert "internal_error" in body


# ---------------------------------------------------------------------------
# 모듈 꼬리 — 이 프로세스가 한 줄이라도 남기는가
# ---------------------------------------------------------------------------


def _module_tree() -> ast.Module:
    return ast.parse(_MODULE.read_text(encoding="utf-8"))


def _module_level_calls(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        call = node.value if isinstance(node, ast.Expr) else getattr(node, "value", None)
        if isinstance(call, ast.Call):
            func = call.func
            names.add(func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", ""))
    return names


def test_logging_is_configured_at_module_level() -> None:
    """🚨 **정본 규칙**: 로깅 설정은 진입점 **모듈 꼬리**에서 한 번만 한다.

    🔴 이것이 없으면 이 서비스는 한 줄도 남기지 않는다. root 로거가 WARNING 이고 핸들러가
       0개이며, uvicorn 은 자기 로거 셋만 설정하고 root 를 건드리지 않는다(PLAN_62 Phase 4
       실측). 침묵은 한가함과 구별되지 않는다([[zero-firings-looks-like-idle]]).

    ⚠️ 앱 팩토리 **안**에서 하면 안 된다. 테스트가 팩토리를 부를 때마다 루트 로거가 바뀐다.
    """
    tree = _module_tree()
    assert "configure_json_logging" in _module_level_calls(tree), (
        "진입점 꼬리에 configure_json_logging 호출이 없다 - 이 서비스는 로그를 남기지 않는다"
    )
    inside = [
        fn.name
        for fn in ast.walk(tree)
        if isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef)
        for call in ast.walk(fn)
        if isinstance(call, ast.Call)
        and getattr(call.func, "id", getattr(call.func, "attr", "")) == "configure_json_logging"
    ]
    assert not inside, f"팩토리 안에서 로깅을 설정한다: {inside}"


def test_the_module_exposes_an_app_object() -> None:
    """🔒 ASGI 서버는 `module:app` 을 찾는다. 이름이 다르면 컨테이너가 뜨지 않는다."""
    assert "app" in {
        target.id
        for node in _module_tree().body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }


def test_the_entry_point_does_not_read_env_at_import() -> None:
    """🚨 환경변수 읽기는 조립(`composition`)이 소유한다.

    🔴 진입점이 직접 읽으면 조립 규약이 두 곳으로 갈리고, 한쪽만 고쳐졌을 때 그 어긋남은
       배포 시점에 아무 신호도 내지 않는다.
    """
    source = _MODULE.read_text(encoding="utf-8")
    assert "os.environ" not in source and "getenv" not in source, (
        "진입점이 환경변수를 직접 읽는다 - composition 으로 옮겨라"
    )


def test_the_drain_exporter_does_not_pretend_to_fail() -> None:
    """🔒 내보낼 트레이스가 없는 것은 flush 실패가 아니다.

    ⚠️ `None` 을 넘기면 드레인이 `AttributeError` 를 잡아 *"flush 실패"* 로 남기고, 그
       거짓 실패가 배포 로그를 채운다.
    """
    from src.infrastructure.api.sandbox_control_main import _NoTraceExporter

    exporter = _NoTraceExporter()
    assert exporter.force_flush() is None
    assert exporter.shutdown() is None
