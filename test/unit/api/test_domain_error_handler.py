"""앱 수준 DomainError 안전망 + prod 인증 미구성 fail-closed — 진단 #17·#11.

라우터별 translate가 놓친 DomainError(예: manager 경로의 CrossTenantAccess)가
sanitized 500으로 새지 않고 타입 기반 고정 상태코드로 매핑됨을 고정한다.
또한 tick 인증 수단이 미구성인 채 prod로 판정되면 내부 표면(/readyz)이 401로
fail-closed됨을 고정한다(composition 기동 가드와의 이중화).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from src.domain.errors import (
    BudgetExhausted,
    CrossTenantAccess,
    DomainError,
    IllegalTransition,
    InvalidValue,
    PermissionDenied,
    RateLimited,
)
from src.infrastructure.api.main import create_app


def _client_raising(exc: Exception) -> TestClient:
    app = create_app(readiness_probe=lambda: [])

    @app.get("/_diag_boom")
    def _boom() -> None:
        raise exc

    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(
    ("exc", "status", "detail"),
    [
        (CrossTenantAccess("t1 -> t2"), 403, "forbidden"),
        (PermissionDenied("staff cannot approve"), 403, "forbidden"),
        (IllegalTransition("committed -> staged"), 409, "illegal_transition"),
        (BudgetExhausted("run budget"), 429, "budget_exhausted"),
        # 🔒 속도 상한은 **기다리면 풀린다** — 422(입력 오류)와 갈라 둔다.
        (RateLimited("uploads per hour"), 429, "rate_limited"),
        (InvalidValue("bad id"), 422, "invalid_input"),
    ],
)
def test_domain_errors_map_to_stable_statuses(exc: Exception, status: int, detail: str) -> None:
    response = _client_raising(exc).get("/_diag_boom")
    assert response.status_code == status
    assert response.json() == {"status": "error", "detail": detail}


def test_cross_tenant_is_403_not_500() -> None:
    """회귀 핵심(진단 #17): cross-tenant 시도가 500으로 기록되면 모니터링 의미론이 왜곡된다."""
    response = _client_raising(CrossTenantAccess("t1 -> t2")).get("/_diag_boom")
    assert response.status_code == 403


def test_domain_error_body_never_leaks_message() -> None:
    response = _client_raising(PermissionDenied("secret-internal-context")).get("/_diag_boom")
    assert "secret-internal-context" not in response.text


def test_unmapped_domain_error_stays_sanitized_500() -> None:
    class _NewDomainError(DomainError):
        pass

    response = _client_raising(_NewDomainError("boom")).get("/_diag_boom")
    assert response.status_code == 500
    assert response.json() == {"status": "error", "detail": "internal_error"}


class TestProdFailClosedWhenTickAuthUnconfigured:
    """요청 경로 가드 검증 — 앱은 dev에서 빌드하고(별도 boot 가드와 분리) 요청 시점에
    prod로 판정되는 상황을 재현한다. boot 가드(RUNTIME_ARTIFACT_MANIFEST_JSON 강제)는
    기존 composition 테스트가 커버한다."""

    def test_readyz_401_in_prod_without_tick_auth(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "dev")
        client = TestClient(create_app(readiness_probe=lambda: []))
        monkeypatch.setenv("APP_ENV", "prod")
        assert client.get("/readyz").status_code == 401

    def test_readyz_open_in_dev_without_tick_auth(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "dev")
        client = TestClient(create_app(readiness_probe=lambda: []))
        assert client.get("/readyz").status_code != 401
