"""Real product HTTP preparation; recorded inquiries are not dispatch receipts."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.composition import parts

from test.integration.test_manager_contact_preparation_pg import effect_counts, repository
from test.integration.test_manager_contact_preparation_pg import inquiry as inquiry
from test.integration.test_manager_contact_source_transaction_pg import (
    contact_source as contact_source,
)
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import _artifacts
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker

pytestmark = [pytest.mark.integration, pytest.mark.security]


def client(item, *, configured=True, service=None):
    actors = {
        "owner": item.owner,
        "staff": ProductIdentity(
            item.owner.tenant_id, item.recipients[0], "staff", item.owner.store_id
        ),
    }
    service = service or PostgresScheduleService(
        item.source.env["app"], contact_preparations=repository(item) if configured else None
    )
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: actors[token],
            schedule_service=service,
        )
    )


def body(item):
    return {
        "case_id": item.source.case_id,
        "recipient_ids": list(item.recipients),
        "message": item.contact.message,
        "window_start": item.contact.window_start.isoformat(),
        "window_end": item.contact.window_end.isoformat(),
        "followup_count": 1,
        "followup_at": item.contact.followup_at.isoformat(),
        "idempotency_key": "http:contact",
    }


def post(api, item, values=None, *, token="owner"):
    return api.post(
        f"/v1/vacancies/{item.vacancy}/contact-preparations",
        headers={"Authorization": f"Bearer {token}"},
        json=values or body(item),
    )


def test_owner_http_creates_replayable_public_review_with_no_runtime_or_delivery(inquiry):
    api = client(inquiry)
    before = effect_counts(inquiry)
    response = post(api, inquiry)
    assert response.status_code == 201, response.text
    public = response.json()
    assert public["runtime_linkage_status"] == "unavailable"
    assert public["recipient_count"] == 2
    assert public["manager_contact_preview"]["contact"] == inquiry.contact.to_payload()
    assert "aggregate_steps" not in public and "step_payloads" not in public
    assert "selected_manager" not in public and "canonical_decision" not in public
    assert post(api, inquiry).json() == public
    assert effect_counts(inquiry) == before


def test_default_product_builder_connects_actual_current_source_when_artifacts_are_configured(
    inquiry, monkeypatch
):
    # Only the installed synthetic artifact manifest is controlled; the source,
    # repository, access checks and product builder execute their normal owners.
    monkeypatch.setattr(parts, "build_runtime_artifact_resolver", _artifacts)
    service = parts.build_schedule_service()
    assert service is not None
    response = post(client(inquiry, service=service), inquiry)
    assert response.status_code == 201, response.text
    assert response.json()["case_id"] == inquiry.source.case_id


@pytest.mark.parametrize("change", ["naive", "missing_time", "private_sender", "duplicate"])
def test_http_rejects_ambiguous_time_or_client_authorship_before_writes(inquiry, change):
    values = body(inquiry)
    if change == "naive":
        values["window_start"] = inquiry.contact.window_start.replace(tzinfo=None).isoformat()
    elif change == "missing_time":
        values.pop("followup_at")
    elif change == "private_sender":
        values["sender"] = {"kind": "human", "principal_id": inquiry.recipients[0]}
    else:
        values["recipient_ids"] = [inquiry.recipients[0]] * 2
    response = post(client(inquiry), inquiry, values)
    assert response.status_code == 422, response.text
    assert (
        inquiry.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_preparations"
        ).fetchone()["n"]
        == 0
    )


def test_unconfigured_source_returns_unavailable_without_creating_a_legacy_contact(inquiry):
    response = post(client(inquiry, configured=False), inquiry)
    assert response.status_code == 503, response.text
    assert (
        inquiry.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_preparations"
        ).fetchone()["n"]
        == 0
    )


def test_staff_cannot_author_an_owner_contact_preparation(inquiry):
    response = post(client(inquiry), inquiry, token="staff")
    assert response.status_code == 403, response.text
    assert (
        inquiry.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_preparations"
        ).fetchone()["n"]
        == 0
    )


def test_http_time_change_requires_a_new_review_key(inquiry):
    api = client(inquiry)
    assert post(api, inquiry).status_code == 201
    values = body(inquiry)
    values["followup_at"] = (inquiry.contact.followup_at + timedelta(minutes=1)).isoformat()
    response = post(api, inquiry, values)
    assert response.status_code == 409, response.text
    assert (
        inquiry.admin.execute(
            "SELECT count(*) AS n FROM manager_vacancy_contact_preparations"
        ).fetchone()["n"]
        == 1
    )


def test_initial_only_http_preserves_v1_scope_without_an_invented_followup(inquiry):
    values = body(inquiry)
    values.update(followup_count=0)
    values.pop("followup_at")
    response = post(client(inquiry), inquiry, values)
    assert response.status_code == 201, response.text
    assert response.json()["manager_contact_preview"]["schema_version"] == 1
    assert "followup_at" not in response.json()["manager_contact_preview"]["contact"]
    row = inquiry.admin.execute(
        "SELECT aggregate_steps FROM manager_vacancy_contact_preparations"
    ).fetchone()
    assert len(row["aggregate_steps"]) == 2
