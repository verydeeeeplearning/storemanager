"""PLAN_40 F06 local official-catalog match read model on PostgreSQL/RLS."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
_OWNER = "grant-owner"
_MANAGER = "grant-manager"
_STAFF = "grant-staff"
_FORGED = "grant-forged"
_PASS = "61000000-0000-0000-0000-000000000001"
_FAIL = "61000000-0000-0000-0000-000000000002"
_STALE = "61000000-0000-0000-0000-000000000003"
_LOW = "61000000-0000-0000-0000-000000000004"
_EXPIRED = "61000000-0000-0000-0000-000000000005"


@pytest.fixture
def grant_client(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,biz_type,region,annual_revenue_krw," 
        "employee_count) VALUES (%s,%s,'A','음식점','서울',50000000,4),"
        "(%s,%s,'B','제조업','부산',1000000,1)",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for actor, role in ((_OWNER, "owner"), (_MANAGER, "store_manager"), (_STAFF, "staff")):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A, role),
        )
    rows = (
        (_PASS, "fresh-pass", "서울", 0.95, 2, _NOW, "20260720"),
        (_FAIL, "wrong-region", "부산", 0.95, 2, _NOW, "20260721"),
        (
            _STALE,
            "stale-pass",
            "서울",
            0.95,
            2,
            datetime(2026, 7, 1, tzinfo=UTC),
            "20260722",
        ),
        (_LOW, "low-confidence", "서울", 0.4, 2, _NOW, "20260723"),
        (_EXPIRED, "expired", "서울", 0.95, 2, _NOW, "20260701"),
    )
    for row_id, external_id, region, confidence, ttl, extracted_at, apply_end in rows:
        pg_admin.execute(
            "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source,source_url,"
            "source_type,trust_level,injection_policy,confidence,ttl_days,extracted_at,"
            "biz_type,region,apply_end) VALUES (%s,NULL,%s,%s,'bizinfo',%s,"
            "'official_api','official','allow',%s,%s,%s,'음식점',%s,%s)",
            (
                row_id,
                external_id,
                external_id,
                f"https://official.example/{external_id}",
                confidence,
                ttl,
                extracted_at,
                region,
                apply_end,
            ),
        )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(
            DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A
        ),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "forged": ProductIdentity(DB_TENANT_A, _FORGED, "store_manager", DB_STORE_A),
    }
    service = PostgresGrantService(app_conn_factory, clock=lambda: _NOW)
    return (
        TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda token: identities[token],
                grant_service=service,
            )
        ),
        pg_admin,
    )


def _matches(client: TestClient, token: str, **params: str):
    return client.get(
        "/v1/grants/matches",
        headers={"Authorization": f"Bearer {token}"},
        params={"store_id": DB_STORE_A, **params},
    )


def test_grant_matches_distinguish_pass_fail_and_block_unsafe_drafts(grant_client):
    client, _ = grant_client

    response = _matches(client, "manager")

    assert response.status_code == 200
    envelope = response.json()
    assert envelope["primary_capability_id"] == "mon03"
    assert envelope["delivery_evidence_level"] == "LOCAL_INTEGRATED"
    assert envelope["data_source_mode"] == "LIVE"
    assert envelope["effect_capability"] == "PROPOSAL_ONLY"
    assert envelope["available_actions"] == []
    items = {item["external_id"]: item for item in envelope["data"]["items"]}
    assert set(items) == {"fresh-pass", "wrong-region", "stale-pass", "low-confidence"}
    assert items["fresh-pass"]["eligibility_status"] == "pass"
    assert items["fresh-pass"]["draft_allowed"] is True
    assert items["wrong-region"]["eligibility_status"] == "fail"
    assert items["wrong-region"]["draft_allowed"] is False
    assert "source_stale_or_unversioned" in items["stale-pass"]["draft_block_reasons"]
    assert "confidence_below_draft_threshold" in items["low-confidence"][
        "draft_block_reasons"
    ]
    assert envelope["data"]["excluded_expired_count"] == 1
    assert envelope["data"]["external_effect_count"] == 0


def test_grant_match_keeps_missing_profile_fact_unknown(grant_client):
    client, admin = grant_client
    admin.execute(
        "UPDATE stores SET region=NULL WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, DB_STORE_A),
    )

    response = _matches(client, "owner", status="unknown")

    assert response.status_code == 200
    data = response.json()["data"]
    assert "region" in data["missing_profile_facts"]
    assert data["items"]
    assert all(item["eligibility_status"] == "unknown" for item in data["items"])
    assert all("region" in item["unknown_rules"] for item in data["items"])


def test_grant_opportunity_exposes_versioned_official_facts_without_submit(grant_client):
    client, _ = grant_client

    response = client.get(
        f"/v1/grants/opportunities/{_PASS}",
        headers={"Authorization": "Bearer owner"},
    )

    assert response.status_code == 200
    envelope = response.json()
    assert envelope["data"]["source"] == "bizinfo"
    assert envelope["data"]["citations"] == ["https://official.example/fresh-pass"]
    assert len(envelope["data"]["source_version"]) == 64
    assert envelope["data"]["submission_capability"] == "USER_MANUAL_ONLY"
    assert envelope["data"]["external_effect_count"] == 0


@pytest.mark.security
def test_grant_matches_enforce_role_membership_and_store_scope(grant_client):
    client, _ = grant_client

    assert _matches(client, "staff").status_code == 403
    assert _matches(client, "forged").status_code == 403
    other_store = client.get(
        "/v1/grants/matches",
        headers={"Authorization": "Bearer manager"},
        params={"store_id": DB_STORE_B},
    )
    assert other_store.status_code == 403

