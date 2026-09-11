"""Typed authoring reads are nullable, scoped and never dispatch writes."""

from unittest.mock import Mock

import pytest
from src.domain.interfaces.ports import WorkPlanAuthoringPort
from src.infrastructure.api.operation_standards import (
    WorkPlanAuthoringHeadView,
    WorkPlanAuthoringSourceView,
)
from test.unit.api.test_operation_standards_api import _HEADERS, _IDENTITY, _client

ROOT = "/v1/operations/standards"
TEMPLATE = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def test_head_returns_required_nulls_and_dispatches_only_the_typed_read():
    service = Mock(spec=WorkPlanAuthoringPort)
    service.head.return_value = {
        "storeId": None,
        "operationKind": "open",
        "observedAt": "2026-09-10T00:00:00Z",
        "layer": "none",
        "overridden": False,
        "effective": None,
        "head": None,
    }
    with _client(service) as client:
        response = client.get(f"{ROOT}/head", params={"operationKind": "open"}, headers=_HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()["effective"] is None and response.json()["head"] is None
    service.head.assert_called_once_with(_IDENTITY, store_id=None, operation_kind="open")
    for method in ("create", "edit", "review", "publish"):
        getattr(service, method).assert_not_called()


def test_historical_source_missing_is_not_reported_as_a_missing_draft():
    service = Mock(spec=WorkPlanAuthoringPort)
    service.source.side_effect = KeyError("internal source ref")
    with _client(service) as client:
        response = client.get(f"{ROOT}/sources/{TEMPLATE}/3", headers=_HEADERS)
    assert response.status_code == 404 and response.json() == {"detail": "declaration_not_found"}
    service.source.assert_called_once_with(_IDENTITY, template_id=TEMPLATE, version=3)


@pytest.mark.parametrize(
    "path",
    [
        f"{ROOT}/head",
        f"{ROOT}/head?operationKind=",
        f"{ROOT}/head?operationKind=open&storeId=bad",
        f"{ROOT}/sources/{TEMPLATE}/0",
    ],
)
def test_invalid_read_parameters_do_not_reach_the_store(path):
    service = Mock(spec=WorkPlanAuthoringPort)
    with _client(service) as client:
        response = client.get(path, headers=_HEADERS)
    assert response.status_code == 422
    service.head.assert_not_called()
    service.source.assert_not_called()


def test_required_nullable_contracts_distinguish_unavailable_source_from_missing_fields():
    head = WorkPlanAuthoringHeadView.model_json_schema(by_alias=True)
    source = WorkPlanAuthoringSourceView.model_json_schema(by_alias=True)
    assert {"head", "effective", "storeId", "layer", "overridden", "observedAt"} <= set(
        head["required"]
    )
    assert {
        "manualBody",
        "unsupportedFields",
        "storeId",
        "declaration",
        "templateId",
        "templateVersion",
    } <= set(source["required"])
    assert {"type": "null"} in source["properties"]["manualBody"]["anyOf"]
