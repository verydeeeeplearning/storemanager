"""Real-PG F10 opportunity -> preview -> manual observation vertical."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.growth import PostgresGrowthService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_DAY = date(2026, 7, 14)
_NOW = datetime(2026, 7, 14, 3, tzinfo=UTC)
_OWNER = "f10-owner"
_SEGMENT = "61000000-0000-4000-8000-000000000001"
_CAMPAIGN = "61000000-0000-4000-8000-000000000002"
_CONSENT_1 = "61000000-0000-4000-8000-000000000003"
_CONSENT_2 = "61000000-0000-4000-8000-000000000004"
_PROFILE_1 = "61000000-0000-4000-8000-000000000005"
_PROFILE_2 = "61000000-0000-4000-8000-000000000006"


@pytest.fixture
def client(pg_admin, app_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A1')",
        (DB_STORE_A, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, _OWNER, DB_STORE_A),
    )
    for consent_id, subject in (
        (_CONSENT_1, "customer:one"),
        (_CONSENT_2, "customer:two"),
    ):
        pg_admin.execute(
            "INSERT INTO consent_records("
            "id,tenant_id,subject_id,purpose,channel,status,version,recorded_at) "
            "VALUES (%s,%s,%s,'marketing','kakao_friendtalk','granted','v1',%s)",
            (consent_id, DB_TENANT_A, subject, _NOW - timedelta(hours=1)),
        )
    for profile_id, subject, consent_id in (
        (_PROFILE_1, "customer:one", _CONSENT_1),
        (_PROFILE_2, "customer:two", _CONSENT_2),
    ):
        pg_admin.execute(
            "INSERT INTO customer_profiles("
            "id,tenant_id,store_id,customer_ref,visits,consent_record_id,"
            "opted_out,sends_in_period,created_at,updated_at) "
            "VALUES (%s,%s,%s,%s,5,%s,false,0,%s,%s)",
            (
                profile_id,
                DB_TENANT_A,
                DB_STORE_A,
                subject,
                consent_id,
                _NOW - timedelta(hours=1),
                _NOW - timedelta(hours=1),
            ),
        )
    pg_admin.execute(
        "INSERT INTO customer_segments("
        "id,tenant_id,store_id,name,purpose,rule,member_count,created_at) "
        "VALUES (%s,%s,%s,'frequent','marketing',%s,2,%s)",
        (
            _SEGMENT,
            DB_TENANT_A,
            DB_STORE_A,
            Jsonb({"min_visits": 1, "frequency_cap": 1}),
            _NOW - timedelta(hours=1),
        ),
    )
    for profile_id in (_PROFILE_1, _PROFILE_2):
        pg_admin.execute(
            "INSERT INTO customer_segment_members(tenant_id,segment_id,customer_id) "
            "VALUES (%s,%s,%s)",
            (DB_TENANT_A, _SEGMENT, profile_id),
        )
    pg_admin.execute(
        "INSERT INTO campaigns("
        "id,tenant_id,store_id,name,kind,status,channel,segment_ref,segment_id,"
        "template_id,message,frequency_cap,template_approved,idempotency_key) "
        "VALUES (%s,%s,%s,'quiet-hours','kakao_friendtalk','draft',"
        "'kakao_friendtalk',%s,%s,'kakao-template-v1','10%% benefit',1,true,'seed:f10')",
        (_CAMPAIGN, DB_TENANT_A, DB_STORE_A, f"segment:{_SEGMENT}", _SEGMENT),
    )
    pg_admin.execute(
        "INSERT INTO forecasts("
        "id,tenant_id,store_id,type,horizon,value,quality_score,data_source,created_at,payload) "
        "VALUES (%s,%s,%s,'demand','1d',20,0.9,'pos',%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _NOW - timedelta(hours=1),
            Jsonb(
                {
                    "active": True,
                    "source": "pos",
                    "peak_units": 50,
                    "expected_units": 20,
                    "staffing_headcount": 5,
                    "order_units": 140,
                    "seasonal_units": 20,
                    "confidence": 0.9,
                    "degraded": False,
                    "reason": "",
                }
            ),
        ),
    )
    pg_admin.execute(
        "INSERT INTO inventory_policies("
        "id,tenant_id,store_id,sku,version,unit,target_cover_days,safety_stock_units,"
        "lead_time_days,pack_size,min_order_qty,supplier_id,freshness_max_hours,"
        "idempotency_key,created_by,created_at) "
        "VALUES (%s,%s,%s,'beans',1,'kg',3,1,2,1,1,'manual',24,'seed:policy','seed',%s)",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, _NOW - timedelta(hours=1)),
    )
    pg_admin.execute(
        "INSERT INTO inventory_snapshots("
        "id,tenant_id,store_id,observed_at,source_mode,source_watermark,lines,"
        "idempotency_key,created_by,created_at) "
        "VALUES (%s,%s,%s,%s,'USER_INPUT','opening-20260714',%s,"
        "'seed:snapshot','seed',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _NOW - timedelta(hours=1),
            Jsonb(
                [
                    {
                        "sku": "beans",
                        "quantity": 100,
                        "unit": "kg",
                        "daily_usage_units": 2,
                        "unit_cost_krw": 1000,
                        "confidence": 0.9,
                    }
                ]
            ),
            _NOW - timedelta(hours=1),
        ),
    )
    pg_admin.execute(
        "INSERT INTO menu_costs("
        "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
        "basis_kind,source,source_ref,effective_from,created_at) "
        "VALUES (%s,%s,%s,'coffee','coffee',2000,10000,true,'recipe','user_input',"
        "'recipe:coffee',%s,%s)",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, _DAY, _NOW - timedelta(hours=1)),
    )
    pg_admin.execute(
        "INSERT INTO sales("
        "id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,source,"
        "source_row_id,business_date,raw_payload_ref,ingested_at) "
        "VALUES (%s,%s,%s,%s,'coffee',10,100000,10,'pos','f10-sale',%s,"
        "'payload://f10-sale',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _NOW - timedelta(hours=2),
            _DAY,
            _NOW - timedelta(hours=1),
        ),
    )
    identity = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: identity,
            growth_service=PostgresGrowthService(
                app_conn_factory,
                clock=lambda: _NOW,
                stale_after=timedelta(hours=24),
            ),
        )
    )


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer owner"}


def test_campaign_preview_manual_result_loop_rechecks_consent(client, pg_admin) -> None:
    opportunity = client.get(
        "/v1/growth/campaign-opportunities",
        headers=_auth(),
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
    )
    assert opportunity.status_code == 200, opportunity.text
    body = opportunity.json()
    assert body["primary_capability_id"] == "gro03"
    assert body["effect_capability"] == "PROPOSAL_ONLY"
    assert body["data"]["outcome"] == "recommend_campaign"
    assert body["data"]["causal_claim_allowed"] is False
    opportunity_id = body["data"]["id"]
    manager_case = pg_admin.execute(
        "SELECT feature_id,source_ref,lifecycle,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND store_id=%s AND source_ref=%s",
        (DB_TENANT_A, DB_STORE_A, f"campaign-opportunity:{opportunity_id}"),
    ).fetchone()
    assert manager_case == {
        "feature_id": "F10",
        "source_ref": f"campaign-opportunity:{opportunity_id}",
        "lifecycle": "detected",
        "approval_refs": [],
        "outbox_refs": [],
        "receipt_refs": [],
    }

    pg_admin.execute(
        "UPDATE consent_records SET status='revoked' WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, _CONSENT_2),
    )
    plan_body = {
        "campaign_id": _CAMPAIGN,
        "expected_version": 0,
        "template_version": "kakao-template-v1",
        "message_body": "오늘 10% 혜택을 확인하세요.",
        "offer": {
            "benefit_type": "percent_discount",
            "benefit_value": 10,
            "message_fact_token": "10%",
            "menu_scope": ["menu:coffee"],
            "inventory_cap": 20,
            "valid_from": "2026-07-14T08:00:00+09:00",
            "valid_until": "2026-07-15T08:00:00+09:00",
            "budget_cap_krw": 50000,
            "margin_floor_rate": 0.2,
        },
        "scheduled_at": "2026-07-14T14:00:00+09:00",
        "expected_cost_krw": 10000,
        "status": "preview",
        "idempotency_key": "f10:plan:campaign:v1",
    }
    plan = client.post(
        f"/v1/growth/campaign-opportunities/{opportunity_id}/plans",
        headers=_auth(),
        json=plan_body,
    )
    assert plan.status_code == 201, plan.text
    plan_json = plan.json()
    assert plan_json["audience_snapshot"]["eligible_subject_refs"] == [_PROFILE_1]
    assert (
        plan_json["audience_snapshot"]["excluded_counts_by_reason"]["consent_missing_or_revoked"]
        == 1
    )
    assert plan_json["message_body"] == "오늘 10% 혜택을 확인하세요."
    assert plan_json["offer"]["benefit_value"] == 10
    assert plan_json["template_approved"] is True
    assert plan_json["effect_capability"] == "PROPOSAL_ONLY"
    assert (
        client.post(
            f"/v1/growth/campaign-opportunities/{opportunity_id}/plans",
            headers=_auth(),
            json=plan_body,
        ).json()["id"]
        == plan_json["id"]
    )
    stale_plan = {
        **plan_body,
        "idempotency_key": "f10:plan:campaign:stale",
    }
    assert (
        client.post(
            f"/v1/growth/campaign-opportunities/{opportunity_id}/plans",
            headers=_auth(),
            json=stale_plan,
        ).status_code
        == 409
    )

    manual_body = {
        "plan_version_id": plan_json["id"],
        "performed_at": "2026-07-14T18:00:00+09:00",
        "observation_start": "2026-07-14",
        "observation_end": "2026-07-14",
        "sends": 1,
        "deliveries": 1,
        "opt_outs": 0,
        "complaints": 0,
        "observed_sales_krw": 120000,
        "measurement_design": "manual_observation",
        "evidence_refs": ["manual:closing-pos-20260714"],
        "limitations": ["no_control_group"],
        "idempotency_key": "f10:manual-result:campaign:v1",
    }
    manual = client.post(
        f"/v1/growth/campaigns/{_CAMPAIGN}/manual-result-attestations",
        headers=_auth(),
        json=manual_body,
    )
    assert manual.status_code == 201, manual.text
    assert manual.json()["provider_receipt"] is False
    assert manual.json()["causal_claim_allowed"] is False
    assert "incremental_sales" not in manual.text
    assert (
        client.post(
            f"/v1/growth/campaigns/{_CAMPAIGN}/manual-result-attestations",
            headers=_auth(),
            json=manual_body,
        ).json()["id"]
        == manual.json()["id"]
    )

    observations = client.get(f"/v1/growth/campaigns/{_CAMPAIGN}/observations", headers=_auth())
    assert observations.status_code == 200
    assert observations.json()["items"][0]["observed_sales_krw"] == 120000
    assert observations.json()["causal_claim_allowed"] is False
    assert "incremental_sales" not in observations.text
