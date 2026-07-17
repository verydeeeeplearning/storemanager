from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.incidents import PostgresIncidentService
from src.infrastructure.api.main import create_app
from src.infrastructure.runtime.incident_signals import PostgresIncidentSignalWorker

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER = "incident-owner"
_STAFF = "incident-staff"
_AUDITOR = "incident-auditor"
_MANAGER_B = "incident-manager-b"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A1'),(%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, actor, store_id, role in (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_B, _MANAGER_B, DB_STORE_B, "store_manager"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor, store_id, role),
        )


@pytest.fixture
def client(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _MANAGER_B, "store_manager", DB_STORE_B),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            incident_service=PostgresIncidentService(app_conn_factory),
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _intake_payload() -> dict[str, object]:
    return {
        "storeId": DB_STORE_A,
        "incidentType": "safety_or_medical",
        "sourceRef": "report:safety-1",
        "redactedSummaryRef": "redacted:safety-1",
        "startedAt": "2026-07-14T09:00:00+09:00",
        "nextCheckAt": "2026-07-14T09:10:00+09:00",
        "currentDanger": None,
        "majorOperationalImpact": False,
        "facts": [
            {
                "factCode": "current_danger",
                "valueRef": "observation:unknown",
                "sourceRef": "source:staff-report",
                "observedAt": "2026-07-14T09:00:00+09:00",
                "status": "unknown",
                "confidence": 0,
            }
        ],
    }


def test_manual_incident_loop_is_durable_human_first_and_external_effect_free(client, pg_admin):
    opened = client.post("/v1/incidents", headers=_auth("staff"), json=_intake_payload())
    assert opened.status_code == 201
    item = opened.json()["item"]
    incident_id = item["incidentId"]
    assert item["severity"] == "S3"
    assert item["humanFirstRequired"] is True
    assert item["humanFirstCta"] == "call_112_or_119_directly"
    assert item["runbookStatus"] == "blocked_unreviewed"
    assert item["runbookBlocker"] == "reviewed_runbook_required"
    assert opened.json()["externalEffectPerformed"] is False
    assert opened.json()["executionPerformed"] is False
    assert (
        client.get(
            "/v1/incidents", headers=_auth("staff"), params={"storeId": DB_STORE_A}
        ).status_code
        == 403
    )

    replay = client.post("/v1/incidents", headers=_auth("staff"), json=_intake_payload())
    assert replay.status_code == 201
    assert replay.json()["deduplicated"] is True
    assert replay.json()["item"]["incidentId"] == incident_id

    staff_ack = client.post(
        f"/v1/incidents/{incident_id}/acknowledge",
        headers=_auth("staff"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 1,
            "occurredAt": "2026-07-14T09:01:00+09:00",
            "nextCheckAt": "2026-07-14T09:15:00+09:00",
        },
    )
    assert staff_ack.status_code == 403

    acknowledged = client.post(
        f"/v1/incidents/{incident_id}/acknowledge",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 1,
            "occurredAt": "2026-07-14T09:01:00+09:00",
            "nextCheckAt": "2026-07-14T09:15:00+09:00",
        },
    )
    assert acknowledged.status_code == 200
    assert acknowledged.json()["item"]["state"] == "acknowledged"

    step = client.post(
        f"/v1/incidents/{incident_id}/steps/check_scene/complete",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 2,
            "occurredAt": "2026-07-14T09:02:00+09:00",
            "nextCheckAt": "2026-07-14T09:20:00+09:00",
            "evidenceRefs": ["evidence:manual-check"],
        },
    )
    assert step.status_code == 409
    assert step.json()["detail"] == "reviewed_runbook_required"

    closed = client.post(
        f"/v1/incidents/{incident_id}/manual-attestations",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 2,
            "resolutionCode": "human_handoff",
            "occurredAt": "2026-07-14T09:03:00+09:00",
            "evidenceRefs": ["evidence:human-handoff"],
            "residualRiskRef": "risk:follow-up-required",
        },
    )
    assert closed.status_code == 200
    assert closed.json()["item"]["state"] == "resolved"
    assert (
        closed.json()["item"]["closureAttestations"][0]["determinationScope"]
        == "operational_human_attestation_only"
    )

    reopened = client.post(
        f"/v1/incidents/{incident_id}/reopen",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 3,
            "occurredAt": "2026-07-14T09:04:00+09:00",
            "nextCheckAt": "2026-07-14T09:30:00+09:00",
            "evidenceRef": "evidence:signal-recurred",
        },
    )
    assert reopened.status_code == 200
    assert reopened.json()["item"]["state"] == "reopened"
    assert reopened.json()["item"]["version"] == 4
    assert len(reopened.json()["item"]["timeline"]) == 4

    listed = client.get("/v1/incidents", headers=_auth("auditor"), params={"storeId": DB_STORE_A})
    assert listed.status_code == 200
    assert [entry["incidentId"] for entry in listed.json()["items"]] == [incident_id]
    assert (
        client.get(
            f"/v1/incidents/{incident_id}",
            headers=_auth("tenant-b"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM incident_events WHERE incident_id=%s",
            (incident_id,),
        ).fetchone()["count"]
        == 4
    )
    manager_case = pg_admin.execute(
        "SELECT feature_id,source_ref,lifecycle,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND store_id=%s AND source_ref=%s",
        (DB_TENANT_A, DB_STORE_A, f"incident:{incident_id}"),
    ).fetchone()
    assert manager_case == {
        "feature_id": "F09",
        "source_ref": f"incident:{incident_id}",
        "lifecycle": "assessing",
        "approval_refs": [],
        "outbox_refs": [],
        "receipt_refs": [],
    }


def test_incident_emergency_execution_routes_are_absent(client):
    for suffix in ("call-112", "call-119", "emergency-call", "physical-control"):
        response = client.post(
            f"/v1/incidents/33333333-3333-4333-8333-333333333333/{suffix}",
            headers=_auth("owner"),
            params={"storeId": DB_STORE_A},
            json={},
        )
        assert response.status_code == 404


def test_public_manual_signal_route_cannot_forge_runtime_telemetry(client):
    observed_at = datetime.now(UTC) - timedelta(minutes=1)
    response = client.post(
        "/v1/incidents/manual-signal-attestations",
        headers=_auth("owner"),
        json={
            "storeId": DB_STORE_A,
            "signals": [
                {
                    "kind": "runtime_connector",
                    "sourceRef": "attestation:not-a-runtime-source",
                    "stateCode": "failed",
                    "observedAt": observed_at.isoformat(),
                    "staleAfter": (observed_at + timedelta(hours=1)).isoformat(),
                    "confidence": 1,
                    "consecutiveFailures": 999,
                    "humanConfirmed": True,
                }
            ],
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "invalid_incident_state"


def test_trusted_connector_worker_creates_one_reported_incident_and_manager_case(
    _seed, app_conn_factory, pg_admin
):
    run_id = str(uuid4())
    outbox_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status) "
        "VALUES (%s,%s,%s,0,'completed')",
        (run_id, DB_TENANT_A, DB_STORE_A),
    )
    pg_admin.execute(
        "INSERT INTO outbox(id,tenant_id,idempotency_key,job_type,payload_ref,status,"
        "attempts,run_id,created_at) VALUES (%s,%s,%s,'notify','payload:connector-failure',"
        "'dead_letter',3,%s,now()-interval '1 minute')",
        (outbox_id, DB_TENANT_A, f"incident-worker:{outbox_id}", run_id),
    )
    worker = PostgresIncidentSignalWorker(app_conn_factory)

    opened = worker.ingest_tenant(DB_TENANT_A)
    assert opened.scanned == 1
    assert opened.created == 1
    assert opened.deduplicated == 0

    incident = pg_admin.execute(
        "SELECT incident_id::text,incident_type FROM incidents WHERE tenant_id=%s "
        "AND store_id=%s",
        (DB_TENANT_A, DB_STORE_A),
    ).fetchone()
    assert incident["incident_type"] == "agent_connector_failure"
    incident_id = incident["incident_id"]
    fact = pg_admin.execute(
        "SELECT status,source_ref FROM incident_facts WHERE tenant_id=%s "
        "AND incident_id=%s",
        (DB_TENANT_A, incident_id),
    ).fetchone()
    assert fact == {"status": "reported", "source_ref": f"outbox:{outbox_id}"}

    replay = worker.ingest_tenant(DB_TENANT_A)
    assert replay.scanned == 1
    assert replay.created == 0
    assert replay.deduplicated == 1
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM incidents WHERE incident_id=%s", (incident_id,)
        ).fetchone()["count"]
        == 1
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM incident_events WHERE incident_id=%s", (incident_id,)
        ).fetchone()["count"]
        == 1
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM manager_cases WHERE tenant_id=%s AND store_id=%s "
            "AND source_ref=%s",
            (DB_TENANT_A, DB_STORE_A, f"incident:{incident_id}"),
        ).fetchone()["count"]
        == 1
    )
