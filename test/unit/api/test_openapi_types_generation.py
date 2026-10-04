"""Deterministic OpenAPI-to-TypeScript artifact and drift gate."""

from __future__ import annotations

from typing import Any

import pytest
from scripts.tools.generate_openapi_types import TARGET, build_openapi_document, render_contract


@pytest.fixture(scope="module")
def openapi_document() -> dict[str, Any]:
    return build_openapi_document()


def test_generated_types_are_byte_current(openapi_document: dict[str, Any]) -> None:
    expected = render_contract(openapi_document)

    assert TARGET.exists(), "run `pnpm api:generate`"
    assert TARGET.read_text(encoding="utf-8") == expected, "run `pnpm api:generate`"


def test_openapi_render_is_deterministic(openapi_document: dict[str, Any]) -> None:
    assert render_contract(openapi_document) == render_contract(openapi_document)


def test_generated_contract_covers_plan40_manager_and_feature_dtos(
    openapi_document: dict[str, Any],
) -> None:
    schemas = set(openapi_document["components"]["schemas"])
    paths = openapi_document["paths"]

    assert {
        "BriefingDTO",
        "CaseDetailDTO",
        "OperationSessionFeatureEnvelopeDTO",
        "ScheduleDetailEnvelopeDTO",
        "MarginFeatureEnvelopeDTO",
        "GrantDossierFeatureEnvelopeDTO",
        "CustomerCaseDTO",
        "IncidentDTO",
        "CampaignOpportunityFeatureEnvelopeDTO",
    } <= schemas
    assert set(paths["/v1/manager/briefings/today"]) == {"get"}
    assert set(paths["/v1/manager/cases/{case_id}/takeover"]) == {"post"}
    # PLAN_68 재방문: 대화 목록(GET)과 새 대화 생성(POST)이 같은 경로에 있다.
    assert set(paths["/v1/manager/conversations"]) == {"get", "post"}
    assert "ManagerConversationPageDTO" in schemas
