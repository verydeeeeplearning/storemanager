"""F03 typed schedule surface and immutable proposal contract."""

from datetime import UTC, datetime

import pytest
import src.infrastructure.api.main as api_main
from fastapi.testclient import TestClient
from pydantic import ValidationError
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.schedules import ScheduleAssignmentDTO, _schedule_diff


def _identity() -> ProductIdentity:
    return ProductIdentity(
        "11111111-1111-1111-1111-111111111111",
        "schedule-owner",
        "owner",
        "aaaaaaaa-1111-1111-1111-111111111111",
    )


def test_schedule_routes_are_typed_fail_closed_and_have_no_effect_endpoint(monkeypatch):
    # `**_kwargs` — `create_app`은 `runtime_gateway`(run 생산자)를 넘긴다. 이 테스트가
    # 보는 것은 라우트 계약이지 배선이 아니므로 인자를 흘려보낸다.
    monkeypatch.setattr(api_main, "build_schedule_service", lambda **_kwargs: None)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda _token: _identity(),
    )

    paths = app.openapi()["paths"]
    assert paths["/v1/schedules"]["get"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ] == {"$ref": "#/components/schemas/ScheduleReadEnvelopeDTO"}
    assert paths["/v1/vacancies"]["get"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ] == {"$ref": "#/components/schemas/VacancyEnvelopeDTO"}
    assert "/v1/schedules/cycles/{cycle_id}/availability/me" in paths
    assert "/v1/schedules/drafts/{draft_id}/approval-request" in paths
    assert paths["/v1/vacancies/{vacancy_id}/me"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"] == {"$ref": "#/components/schemas/VacancySelfEnvelopeDTO"}
    assert "/v1/vacancies/{vacancy_id}/responses/me" in paths
    assert "/v1/vacancies/{vacancy_id}/withdrawals/me" in paths
    assert "/v1/vacancies/{vacancy_id}/objections/me" in paths
    assert "/v1/vacancies/{vacancy_id}/fairness-reviews" in paths
    assert "/v1/vacancies/{vacancy_id}/approval-previews" in paths
    assert "/v1/schedules/{id}/confirm" not in paths
    contact_path = "/v1/vacancies/{vacancy_id}/contact-preparations"
    assert paths[contact_path]["post"]["responses"]["201"]["content"]["application/json"][
        "schema"
    ] == {"$ref": "#/components/schemas/VacancyContactPreparationDTO"}
    assert all(
        "share" not in path and ("contact" not in path or path == contact_path) for path in paths
    )

    self_fields = set(app.openapi()["components"]["schemas"]["VacancySelfStatusDTO"]["properties"])
    assert {
        "attendance_record_id",
        "absence_evidence_ref",
        "staff_id",
        "candidate_order",
        "hard_evidence",
        "soft_evidence",
        "payload",
    }.isdisjoint(self_fields)

    client = TestClient(app)
    params = {
        "store_id": "aaaaaaaa-1111-1111-1111-111111111111",
        "date_from": "2026-07-13",
        "date_to": "2026-07-19",
    }
    assert client.get("/v1/schedules", params=params).status_code == 401
    assert (
        client.get(
            "/v1/schedules",
            params=params,
            headers={"Authorization": "Bearer owner"},
        ).status_code
        == 503
    )


def test_schedule_diff_is_stable_and_exact():
    previous = [
        {
            "assignment_id": "a",
            "staff_id": "staff-a",
            "start_at": "2026-07-13T09:00:00+09:00",
        },
        {"assignment_id": "removed", "staff_id": "staff-b"},
    ]
    current = [
        {
            "assignment_id": "a",
            "staff_id": "staff-a",
            "start_at": "2026-07-13T10:00:00+09:00",
        },
        {"assignment_id": "added", "staff_id": "staff-c"},
    ]

    diff = _schedule_diff(previous, current)

    assert [item["assignment_id"] for item in diff["added"]] == ["added"]
    assert [item["assignment_id"] for item in diff["removed"]] == ["removed"]
    assert diff["changed"] == [
        {
            "assignment_id": "a",
            "before": previous[0],
            "after": current[0],
        }
    ]


def test_assignment_never_treats_missing_availability_as_evidence():
    base = {
        "assignment_id": "a",
        "staff_id": "staff-a",
        "start_at": datetime(2026, 7, 13, 9, tzinfo=UTC),
        "end_at": datetime(2026, 7, 13, 17, tzinfo=UTC),
    }
    assignment = ScheduleAssignmentDTO(**base)
    assert assignment.availability_basis == "missing"
    assert assignment.availability_ref is None

    with pytest.raises(ValidationError):
        ScheduleAssignmentDTO(**base, availability_ref="pretend-evidence")
    employee_submission = ScheduleAssignmentDTO(
        **base,
        availability_basis="employee_submission",
        availability_ref="state:schedule_availability_versions:version-1:v1",
    )
    assert employee_submission.availability_basis == "employee_submission"
    with pytest.raises(ValidationError):
        ScheduleAssignmentDTO(**base, availability_basis="employee_submission")
