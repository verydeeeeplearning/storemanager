"""재방문할 때도 미완료 업로드를 읽되 처리된 증빙과 혼동하지 않습니다."""

from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.tax_handoff_packets import TaxHandoffPacketService
from src.domain.value_objects import tax_handoff_packet as tax
from src.domain.value_objects.knowledge import IngestStatus
from test.unit.api import test_tax_handoff_packets_contract as http_fixtures
from test.unit.application import test_tax_handoff_packets as fixtures


def state():
    return tax.TaxHandoffWorkspace(
        fixtures.ACTOR.tenant_id,
        fixtures.STORE,
        fixtures.DAY,
        fixtures.DAY,
        fixtures.NOW,
        (),
        None,
        (),
        (),
        (),
    )


def upload(status, *, store=fixtures.STORE):
    factory = getattr(tax, "TaxHandoffUpload", None)
    assert callable(factory), "tax upload status projection is not implemented"
    return factory(str(uuid4()), store, "합성 세무 증빙", fixtures.NOW, status)


def read(value):
    repository = SimpleNamespace(workspace=lambda *args, **kwargs: value)
    service = TaxHandoffPacketService(repository, clock=lambda: fixtures.NOW)
    client = http_fixtures.TaxHandoffPacketHttpTests().client_for(service)
    return client.get(
        "/v1/finance/tax-handoff/workspace",
        params={
            "store_id": fixtures.STORE,
            "period_start": fixtures.DAY.isoformat(),
            "period_end": fixtures.DAY.isoformat(),
        },
    )


def test_old_workspace_has_an_empty_upload_list():
    response = read(state())
    assert response.status_code == 200, response.text
    assert response.json().get("uploads") == []


def test_pending_failed_and_processed_jobs_are_metadata_without_ready_evidence():
    uploads = tuple(
        upload(status)
        for status in (
            IngestStatus.PENDING,
            IngestStatus.FAILED,
            IngestStatus.PROCESSED,
        )
    )
    response = read(replace(state(), uploads=uploads))
    assert response.status_code == 200, response.text
    payload = response.json()
    assert [item["ingest_status"] for item in payload["uploads"]] == [
        "pending",
        "failed",
        "processed",
    ]
    assert all(
        set(item) == {"track_id", "store_id", "title", "uploaded_at", "ingest_status"}
        for item in payload["uploads"]
    )
    assert payload["documents"] == payload["links"] == payload["packets"] == []
    assert response.headers["cache-control"] == "no-store"


def test_tenant_wide_job_metadata_is_accepted_within_the_authorized_workspace():
    response = read(replace(state(), uploads=(upload(IngestStatus.PENDING, store=None),)))
    assert response.status_code == 200, response.text
    assert response.json()["uploads"][0]["store_id"] is None


@pytest.mark.parametrize("status", [IngestStatus.PENDING, IngestStatus.FAILED])
def test_a_different_store_job_is_denied_before_projection(status):
    foreign = upload(status, store=str(uuid4()))
    response = read(replace(state(), uploads=(foreign,)))
    assert response.status_code == 403, response.text
