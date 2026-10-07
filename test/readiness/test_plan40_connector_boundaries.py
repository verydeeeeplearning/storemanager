"""PLAN_40 readiness sensor for absent generic effect routes.

PLAN_70 Phase 2 에서 커넥터 플래그 7개를 지웠다. 이 파일은 그 플래그가 기본 닫힘인지도 함께
보았으나 지금은 금지된 효과 라우트가 존재하지 않는지만 본다. 아래 시험 함수의 이름은
`test/readiness/readiness_manifest.json` 의 `test_id` 가 가리키므로 바꾸지 않는다.
"""

from __future__ import annotations

import re

import pytest
from src.infrastructure.api.main import create_app

pytestmark = [pytest.mark.readiness]

FORBIDDEN_ROUTES = {
    "/v1/manager/execute",
    "/v1/orders/{id}/auto-submit",
    "/v1/growth/reviews/{id}/auto-publish",
    "/v1/customer-cases/{id}/refund",
    "/v1/growth/campaigns/{id}/auto-dispatch",
    "/v1/grants/{id}/submit",
    "/v1/incidents/{id}/call-emergency-service",
}


def _normalize_route(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{id}", path)


def test_plan40_connector_writes_default_off_and_forbidden_routes_absent() -> None:
    app = create_app(readiness_probe=lambda: [], tick_runner=lambda: {})
    paths = set(app.openapi()["paths"])
    normalized = {_normalize_route(path) for path in paths}

    assert FORBIDDEN_ROUTES.isdisjoint(normalized)
    assert "/v1/manager/briefings/today" in paths
    assert "/v1/growth/campaign-opportunities" in paths
    assert "/v1/incidents/{incident_id}/approval-request" in paths
