"""PLAN_40 readiness sensor for disabled writes and absent generic effect routes."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.infrastructure.api.main import create_app

pytestmark = [pytest.mark.readiness]

ROOT = Path(__file__).resolve().parents[2]
WRITE_FLAGS = (
    "CONNECTOR_GOOGLE_REPLY_WRITE",
    "CONNECTOR_KAKAO_EMPLOYEE_NOTIFY",
    "CONNECTOR_KAKAO_CAMPAIGN_WRITE",
    "CONNECTOR_SUPPLIER_ORDER_WRITE",
    "CONNECTOR_INCIDENT_CONTACT_WRITE",
)
FORBIDDEN_ROUTES = {
    "/v1/manager/execute",
    "/v1/orders/{id}/auto-submit",
    "/v1/growth/reviews/{id}/auto-publish",
    "/v1/customer-cases/{id}/refund",
    "/v1/growth/campaigns/{id}/auto-dispatch",
    "/v1/grants/{id}/submit",
    "/v1/incidents/{id}/call-emergency-service",
}


def _env_defaults() -> dict[str, str]:
    defaults: dict[str, str] = {}
    for raw_line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        defaults[key.strip()] = value.partition("#")[0].strip().lower()
    return defaults


def _normalize_route(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{id}", path)


def test_plan40_connector_writes_default_off_and_forbidden_routes_absent() -> None:
    defaults = _env_defaults()
    assert {flag: defaults.get(flag) for flag in WRITE_FLAGS} == {
        flag: "false" for flag in WRITE_FLAGS
    }

    app = create_app(readiness_probe=lambda: [], tick_runner=lambda: {})
    paths = set(app.openapi()["paths"])
    normalized = {_normalize_route(path) for path in paths}

    assert FORBIDDEN_ROUTES.isdisjoint(normalized)
    assert "/v1/manager/briefings/today" in paths
    assert "/v1/growth/campaign-opportunities" in paths
    assert "/v1/incidents/{incident_id}/approval-request" in paths
